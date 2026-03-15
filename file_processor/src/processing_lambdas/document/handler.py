# file_processor/src/processing_lambdas/document/handler.py
"""
Document Processing Lambda — Entry Point (Refactored).

This Lambda is triggered by SQS messages sent from the Business Service
after a user uploads a document.

Flow:
  1. SQS delivers message(s) to this Lambda
  2. Each message is validated with Pydantic → DocumentProcessingMessage
  3. Gate Service checks: duplicates, storage limits, rate limits, S3 file exists
  4. If gate passes → DocumentProcessingService processes: parse → chunk → embed → store
  5. MongoDB document status updated throughout (pending → processing → completed/failed)

Architecture:
  Uses DocumentProcessingContainer which extends CoreInfraContainer.
  All configuration comes from document_worker_config.yaml.
"""
import json

from dependency_injector.wiring import inject, Provide
from pydantic import ValidationError

from file_processor.di import (
    DocumentProcessingContainer,
    validate_container_configuration,
)
from file_processor.model.document_models import (
    DocumentProcessingMessage,
    DocumentProcessingContext,
)
from file_processor.service import DocumentProcessingService
from shared_layer.logging import StructuredLogger

# ── Module-level init (runs once per Lambda cold start) ─────────────────────
container = DocumentProcessingContainer()
validate_container_configuration(container)
container.wire(modules=[__name__])

logger = StructuredLogger.get_logger("document-lambda")


# ── Lambda Handler ──────────────────────────────────────────────────────────

def lambda_handler(event, context):
    """
    Document Processing Lambda — handles SQS batch of document processing messages.
    
    Each SQS record contains a JSON message from the Business Service with
    document metadata (document_id, s3_key, etc). See DocumentProcessingMessage model.
    """
    try:
        logger.info(
            "Lambda invoked",
            component="DocumentLambda",
            record_count=len(event.get("Records", [])),
        )
        
        # Validate we have SQS records
        records = event.get("Records", [])
        if not records:
            raise ValueError("No SQS records in event")
        
        # Get the processing service from container
        processing_service: DocumentProcessingService = container.document_processing_service()
        
        # Process each record independently
        results = []
        for record in records:
            result = _process_single_record(record, processing_service)
            results.append(result)
        
        successful = sum(1 for r in results if r.get("status") == "processed")
        failed = len(results) - successful
        
        logger.info(
            "Lambda complete",
            component="DocumentLambda",
            total=len(results),
            successful=successful,
            failed=failed,
        )
        
        return {
            "status": "Completed",
            "records_processed": len(results),
            "successful": successful,
            "failed": failed,
            "results": results,
        }
    
    except Exception as e:
        logger.error("Lambda failed", component="DocumentLambda", error=str(e))
        return {"status": "Error", "message": str(e)}


# ── Record Processing ───────────────────────────────────────────────────────

def _process_single_record(
    record: dict,
    processing_service: DocumentProcessingService,
) -> dict:
    """
    Process one SQS record through the Gate → Process pipeline.
    
    Steps:
      1. Parse JSON from SQS body
      2. Validate with Pydantic (DocumentProcessingMessage)
      3. Run Gate checks (duplicates, limits, rate limiting)
      4. If gate passes → run processing pipeline (parse → chunk → embed → store)
    
    Returns:
        Dict with document_id, status, and any error details.
    """
    
    # ── Step 1: Parse SQS message body ──────────────────────────────────
    try:
        sqs_body = json.loads(record["body"])
    except (json.JSONDecodeError, KeyError) as e:
        logger.error("Invalid SQS record", component="DocumentLambda", error=str(e))
        return {"status": "error", "reason": f"Invalid SQS record: {e}"}
    
    # ── Step 2: Validate with Pydantic ──────────────────────────────────
    try:
        message = DocumentProcessingMessage(**sqs_body)
    except ValidationError as ve:
        logger.error(
            "Message validation failed",
            component="DocumentLambda",
            errors=ve.errors(),
        )
        return {
            "status": "error",
            "reason": "Invalid message format",
            "details": ve.errors(),
        }
    
    logger.info(
        "Message validated",
        component="DocumentLambda",
        document_id=message.document_id,
        action=message.action,
        filename=message.filename,
    )
    
    # ── Step 3: Gate validation ─────────────────────────────────────────
    gate_result = processing_service.validate_request(message)
    
    if gate_result.action != "process":
        logger.info(
            "Gate blocked processing",
            component="DocumentLambda",
            document_id=message.document_id,
            gate_action=gate_result.action,
            reason=gate_result.reason,
        )
        return {
            "document_id": message.document_id,
            "status": gate_result.action,
            "reason": gate_result.reason,
        }
    
    # ── Step 4: Build processing context ────────────────────────────────
    context = DocumentProcessingContext(
        document_id=message.document_id,
        user_id=message.user_id,
        business_id=message.business_id,
        filename=message.filename,
        mime_type=message.mime_type,
        file_format=message.filename.rsplit(".", 1)[-1].lower() if "." in message.filename else "unknown",
        s3_bucket=message.s3_bucket,
        s3_key=message.s3_key,
        file_size=message.file_size,
        vertical=message.vertical,
        metadata=message.metadata,
    )
    
    # ── Step 5: Process document ────────────────────────────────────────
    result = processing_service.process(context)
    
    return {
        "document_id": message.document_id,
        "status": "processed" if result.status == "completed" else "failed",
        "chunks_count": result.chunks_count,
        "error": result.error_message,
    }
