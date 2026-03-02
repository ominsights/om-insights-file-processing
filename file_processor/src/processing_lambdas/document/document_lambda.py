# file_processor/src/processing_lambdas/document/document_gate_lambda.py
"""
Document Gate Lambda Handler.

This Lambda is triggered by the SQS queue. It validates each document
processing request before the Worker Lambda processes it.

Flow:
  SQS → Gate Lambda → validates → forwards to Worker (via SQS visibility or direct invoke)

For MVP: Gate and Worker run in the same Lambda invocation.
The gate validates first, then the worker processes. When scaling,
these can be split into separate Lambdas with separate queues.
"""
import json

from file_processor.model.document_models import DocumentProcessingMessage
from file_processor.services.impl.document_gate_service import DocumentGateService
from file_processor.services.impl.document_worker_service_impl import DocumentWorkerServiceImpl
from shared_layer.logging.logger import Logger

logger = Logger()


def lambda_handler(event, context):
    """
    Document Processing Lambda — Gate + Worker combined (MVP).

    For MVP, both gate validation and document processing happen
    in a single Lambda invocation. This avoids extra queue hops
    while keeping the code cleanly separated.
    """
    # Import here to avoid circular imports during container init
    from file_processor.src.processing_lambdas.document.container import DocumentContainer

    container = None
    try:
        logger.info("✅ Document Processing Lambda invoked.")

        # Initialize container
        container = DocumentContainer()
        container.init_resources()

        # Validate SQS event
        if "Records" not in event or not event["Records"]:
            raise ValueError("Invalid SQS Event: No Records found.")

        results = []
        for record in event["Records"]:
            result = _process_record(record, container)
            results.append(result)

        return {
            "status": "Completed",
            "records_processed": len(results),
            "results": results,
        }

    except Exception as e:
        logger.exception("❌ Document Processing Lambda failed.")
        return {"status": "Error", "message": str(e)}

    finally:
        if container:
            container.shutdown_resources()


def _process_record(record: dict, container) -> dict:
    """Process a single SQS record through gate → worker pipeline."""
    try:
        # Parse SQS message body
        sqs_body = json.loads(record["body"])
        logger.info(f"📩 Message: {json.dumps(sqs_body, indent=2)}")

        # Validate with Pydantic
        message = DocumentProcessingMessage(**sqs_body)
        logger.info(f"✅ Validated: doc_id={message.document_id}, "
                    f"action={message.action}, file={message.filename}")

        # Gate validation
        gate_service: DocumentGateService = container.gate_service()
        gate_result = gate_service.validate_and_route(message)

        if gate_result.action != "process":
            logger.info(f"🚪 Gate blocked: {gate_result.action} — {gate_result.reason}")
            return {
                "document_id": message.document_id,
                "status": gate_result.action,
                "reason": gate_result.reason,
            }

        # Worker processing (gate passed)
        worker_service: DocumentWorkerServiceImpl = container.worker_service()
        result = worker_service.process_data(message)

        return {
            "document_id": message.document_id,
            "status": "processed",
            "result": result,
        }

    except json.JSONDecodeError as e:
        logger.error(f"❌ Invalid JSON in SQS message: {e}")
        return {"status": "error", "reason": f"Invalid JSON: {e}"}
    except Exception as e:
        logger.exception(f"❌ Failed to process record")
        return {"status": "error", "reason": str(e)}
