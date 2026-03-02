# file_processor/src/processing_lambdas/document/document_lambda.py
"""
Document Processing Lambda Handler.

For MVP: Gate + Worker combined in a single Lambda invocation.
Gate validates first, then worker processes.

Follows Sales Lambda pattern:
- Container initialized at module level (per cold start, not per invocation)
- @logger.inject_lambda_context for trace correlation
- @inject for DI wiring
"""
import json

from dependency_injector.wiring import inject
from pydantic import ValidationError

from file_processor.model.document_models import DocumentProcessingMessage
from file_processor.services.impl.document_gate_service import DocumentGateService
from file_processor.services.impl.document_worker_service_impl import DocumentWorkerServiceImpl
from file_processor.src.processing_lambdas.document.container import DocumentContainer
from shared_layer.logging import StructuredLogger

# ── Module-level initialization (runs once per cold start) ──────────────────
container=DocumentContainer()
container.init_resources()

logger=StructuredLogger.get_logger("document-lambda")

container.wire(modules=[__name__])


@logger.inject_lambda_context(correlation_id_path=StructuredLogger.OM_CORRELATION_ID_PATH)
@inject
def lambda_handler(event, context):
	"""
	Document Processing Lambda — Gate + Worker combined (MVP).

	For MVP, both gate validation and document processing happen
	in a single Lambda invocation. This avoids extra queue hops
	while keeping the code cleanly separated.
	"""
	try:
		logger.info("Document Processing Lambda invoked", component="DocumentLambda")
		
		# Validate SQS event
		if "Records" not in event or not event["Records"]:
			raise ValueError("Invalid SQS Event: No Records found.")
		
		results=[]
		for record in event["Records"]:
			result=_process_record(record)
			results.append(result)
		
		return {"status": "Completed", "records_processed": len(results), "results": results, }
	
	except Exception as e:
		logger.error("Document Processing Lambda failed", component="DocumentLambda", error=str(e))
		return {"status": "Error", "message": str(e)}
	
	finally:
		container.shutdown_resources()


def _process_record(record: dict) -> dict:
	"""Process a single SQS record through gate → worker pipeline."""
	try:
		# Parse SQS message body
		sqs_body=json.loads(record["body"])
		logger.info("Received SQS message", component="DocumentLambda", message_keys=list(sqs_body.keys()))
		
		# Validate with Pydantic
		try:
			message=DocumentProcessingMessage(**sqs_body)
		except ValidationError as ve:
			logger.error("Invalid SQS message format", component="DocumentLambda", errors=ve.errors())
			return {"status": "error", "reason": "Invalid message format", "details": ve.errors()}
		
		logger.info("Message validated", component="DocumentLambda", document_id=message.document_id,
					action=message.action, filename=message.filename)
		
		# Gate validation
		gate_service: DocumentGateService=container.gate_service()
		gate_result=gate_service.validate_and_route(message)
		
		if gate_result.action!="process":
			logger.info("Gate blocked", component="DocumentLambda", document_id=message.document_id,
						gate_action=gate_result.action, reason=gate_result.reason)
			return {"document_id": message.document_id, "status": gate_result.action, "reason": gate_result.reason, }
		
		# Worker processing (gate passed)
		worker_service: DocumentWorkerServiceImpl=container.worker_service()
		result=worker_service.process_data(message)
		
		return {"document_id": message.document_id, "status": "processed", "result": result, }
	
	except json.JSONDecodeError as e:
		logger.error("Invalid JSON in SQS message", component="DocumentLambda", error=str(e))
		return {"status": "error", "reason": f"Invalid JSON: {e}"}
	except Exception as e:
		logger.error("Failed to process record", component="DocumentLambda", error=str(e))
		return {"status": "error", "reason": str(e)}