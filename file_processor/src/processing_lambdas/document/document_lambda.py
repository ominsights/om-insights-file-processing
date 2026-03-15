# file_processor/src/processing_lambdas/document/document_lambda.py
"""
Document Processing Lambda — Entry Point.

This Lambda is triggered by SQS messages sent from the Business Service
after a user uploads a document. It combines Gate + Worker in a single
invocation for MVP simplicity.

Flow:
  1. SQS delivers message(s) to this Lambda
  2. Each message is validated with Pydantic → DocumentProcessingMessage
  3. Gate Service checks: duplicates, storage limits, rate limits, S3 file exists
  4. If gate passes → Worker Service processes: parse → chunk → embed → store
  5. MongoDB document status updated throughout (pending → processing → completed/failed)
"""
import json

from dependency_injector.wiring import inject
from pydantic import ValidationError

from file_processor.model.document_models import DocumentProcessingMessage
from file_processor.services.impl.document_gate_service import DocumentGateService
from file_processor.services.impl.document_worker_service_impl import DocumentWorkerServiceImpl
from file_processor.src.processing_lambdas.document.container import DocumentContainer
from shared_layer.logging import StructuredLogger

# ── Module-level init (runs once per Lambda cold start) ─────────────────────
container=DocumentContainer()
container.init_resources()
container.wire(modules=[__name__])

logger=StructuredLogger.get_logger("document-lambda")


# ── Lambda Handler ──────────────────────────────────────────────────────────

@inject
def lambda_handler(event, context):
	"""
	Document Processing Lambda — handles SQS batch of document processing messages.

	Each SQS record contains a JSON message from the Business Service with
	document metadata (document_id, s3_key, etc). See DocumentProcessingMessage model.
	"""
	try:
		logger.info("Lambda invoked", component="DocumentLambda", record_count=len(event.get("Records", [])))
		
		# Validate we have SQS records
		records=event.get("Records", [])
		if not records:
			raise ValueError("No SQS records in event")
		
		# Process each record independently
		results=[]
		for record in records:
			result=_process_single_record(record)
			results.append(result)
		
		successful=sum(1 for r in results if r.get("status")=="processed")
		failed=len(results) - successful
		logger.info("Lambda complete", component="DocumentLambda", total=len(results), successful=successful,
					failed=failed)
		
		return {"status": "Completed", "records_processed": len(results), "successful": successful, "failed": failed,
			"results": results, }
	
	except Exception as e:
		logger.error("Lambda failed", component="DocumentLambda", error=str(e))
		return {"status": "Error", "message": str(e)}
	
	finally:
		container.shutdown_resources()


# ── Record Processing ───────────────────────────────────────────────────────

def _process_single_record(record: dict) -> dict:
	"""
	Process one SQS record through the Gate → Worker pipeline.

	Steps:
	  1. Parse JSON from SQS body
	  2. Validate with Pydantic (DocumentProcessingMessage)
	  3. Run Gate checks (duplicates, limits, rate limiting)
	  4. If gate passes → run Worker (parse → chunk → embed → store)

	Returns:
		Dict with document_id, status, and any error details.
	"""
	
	# ── Step 1: Parse SQS message body ──────────────────────────────────
	try:
		sqs_body=json.loads(record["body"])
	except (json.JSONDecodeError, KeyError) as e:
		logger.error("Invalid SQS record", component="DocumentLambda", error=str(e))
		return {"status": "error", "reason": f"Invalid SQS record: {e}"}
	
	# ── Step 2: Validate with Pydantic ──────────────────────────────────
	try:
		message=DocumentProcessingMessage(**sqs_body)
	except ValidationError as ve:
		logger.error("Message validation failed", component="DocumentLambda", errors=ve.errors())
		return {"status": "error", "reason": "Invalid message format", "details": ve.errors()}
	
	logger.info("Message validated", component="DocumentLambda", document_id=message.document_id, action=message.action,
				filename=message.filename)
	
	# ── Step 3: Gate validation ─────────────────────────────────────────
	gate_service: DocumentGateService=container.gate_service()
	gate_result=gate_service.validate_and_route(message)
	
	if gate_result.action!="process":
		logger.info("Gate blocked processing", component="DocumentLambda", document_id=message.document_id,
					gate_action=gate_result.action, reason=gate_result.reason)
		return {"document_id": message.document_id, "status": gate_result.action, "reason": gate_result.reason, }
	
	# ── Step 4: Worker processing (gate passed) ─────────────────────────
	worker_service: DocumentWorkerServiceImpl=container.worker_service()
	result=worker_service.process_data(message)
	
	return {"document_id": message.document_id, "status": "processed", "result": result, }