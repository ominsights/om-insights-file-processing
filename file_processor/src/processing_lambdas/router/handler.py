# file_processor/src/processing_lambdas/router/handler.py
"""
Router Lambda — Gate Validation Entry Point.

This Lambda is triggered by SQS messages from the Business Service.
It performs ONLY gate validation, then forwards valid messages to Worker SQS.

Flow:
  1. SQS delivers message(s) from Business Service
  2. Validate message format (Pydantic)
  3. Gate checks: duplicates, limits, rate limiting, S3 file exists
  4. If valid → forward to Worker SQS queue
  5. If invalid → log and skip (no retry)

Architecture (from FILE_PROCESSING_DESIGN_DECISION.md):
┌─────────────────────────────────────────────────────────────────────────────┐
│  S3 Upload Event                                                             │
│       │                                                                      │
│       ▼                                                                      │
│  ┌─────────────┐                                                            │
│  │  Input SQS  │  ← Business Service sends metadata here                    │
│  └──────┬──────┘                                                            │
│         │                                                                    │
│         ▼                                                                    │
│  ┌─────────────────────────────────────┐                                    │
│  │         ROUTER LAMBDA (this file)   │                                    │
│  │  • Validate message format          │  ← Fast, cheap, stateless          │
│  │  • Check duplicates (MongoDB)       │                                    │
│  │  • Check storage limits             │                                    │
│  │  • Check rate limits                │                                    │
│  │  • Verify S3 file exists            │                                    │
│  └──────┬──────────────────────────────┘                                    │
│         │                                                                    │
│         │ If valid                                                           │
│         ▼                                                                    │
│  ┌─────────────┐                                                            │
│  │  Worker SQS │  ← Decouples router from worker                            │
│  └─────────────┘                                                            │
└─────────────────────────────────────────────────────────────────────────────┘

Lambda Specs (from design doc):
  - Memory: 256 MB
  - Timeout: 30 sec
  - Concurrency: 100
"""
import json

from dependency_injector.wiring import inject, Provide
from pydantic import ValidationError

from file_processor.core.interfaces import GateProtocol
from file_processor.exceptions import GateValidationError
from file_processor.model.document_models import DocumentProcessingMessage, GateResult
from file_processor.src.processing_lambdas.router.container import (RouterContainer, validate_router_configuration, )
from shared_layer.logging import StructuredLogger

# ── Module-level init (runs once per Lambda cold start) ─────────────────────
container=RouterContainer()
validate_router_configuration(container)
container.wire(modules=[__name__])

logger=StructuredLogger.get_logger("router-lambda")


# ── Lambda Handler ──────────────────────────────────────────────────────────

@inject
def lambda_handler(event, context, gate_service: GateProtocol = Provide[RouterContainer.gate_service],
		sqs_client=Provide[RouterContainer.sqs_client], ):
	"""
	Router Lambda — validates messages and forwards to Worker queue.
	
	Args:
		event: SQS event with Records array
		context: Lambda context
		gate_service: Injected gate service for validation
		sqs_client: Injected SQS client for forwarding
		
	Returns:
		Dict with processing results and batch item failures for partial retry
	"""
	try:
		records=event.get("Records", [])
		logger.info("Router Lambda invoked", component="RouterLambda", record_count=len(records), )
		
		if not records:
			return {"status": "NoRecords", "message": "No SQS records in event"}
		
		# Get worker queue URL from config
		worker_queue_url=container.router_config.sqs.worker_queue_url()
		
		# Process each record
		results=[]
		batch_item_failures=[]
		
		for record in records:
			result=_process_record(record=record, gate_service=gate_service, sqs_client=sqs_client,
				worker_queue_url=worker_queue_url, )
			results.append(result)
			
			# Track failures for SQS partial batch response
			if result.get("status")=="error" and result.get("retryable", False):
				batch_item_failures.append({"itemIdentifier": record.get("messageId")})
		
		# Summary
		forwarded=sum(1 for r in results if r.get("status")=="forwarded")
		rejected=sum(1 for r in results if r.get("status") in ("rejected", "skipped"))
		errors=sum(1 for r in results if r.get("status")=="error")
		
		logger.info("Router Lambda complete", component="RouterLambda", total=len(results), forwarded=forwarded,
			rejected=rejected, errors=errors, )
		
		return {"status": "Completed", "records_processed": len(results), "forwarded": forwarded, "rejected": rejected,
			"errors": errors, "batchItemFailures": batch_item_failures, }
	
	except Exception as e:
		logger.error("Router Lambda failed", component="RouterLambda", error=str(e))
		# Return all records as failures for retry
		return {"status": "Error", "message": str(e),
			"batchItemFailures": [{"itemIdentifier": r.get("messageId")} for r in event.get("Records", [])]}


# ── Record Processing ───────────────────────────────────────────────────────

def _process_record(record: dict, gate_service: GateProtocol, sqs_client, worker_queue_url: str, ) -> dict:
	"""
	Process one SQS record through gate validation.
	
	Steps:
	  1. Parse JSON from SQS body
	  2. Validate with Pydantic (DocumentProcessingMessage)
	  3. Run Gate checks (duplicates, limits, rate limiting, S3 exists)
	  4. If valid → forward to Worker SQS
	  5. If invalid → return rejection reason
	
	Returns:
		Dict with document_id, status, and any error details.
	"""
	message_id=record.get("messageId", "unknown")
	
	# ── Step 1: Parse SQS message body ──────────────────────────────────
	try:
		sqs_body=json.loads(record["body"])
	except (json.JSONDecodeError, KeyError) as e:
		logger.error("Invalid SQS record", component="RouterLambda", message_id=message_id, error=str(e), )
		return {"message_id": message_id, "status": "error", "reason": f"Invalid SQS record: {e}", "retryable": False, }
	
	# ── Step 2: Validate with Pydantic ──────────────────────────────────
	try:
		message=DocumentProcessingMessage(**sqs_body)
	except ValidationError as ve:
		logger.error("Message validation failed", component="RouterLambda", message_id=message_id, errors=ve.errors(), )
		return {"message_id": message_id, "status": "error", "reason": "Invalid message format", "details": ve.errors(),
			"retryable": False, }
	
	logger.info("Message validated", component="RouterLambda", document_id=message.document_id, action=message.action,
		filename=message.filename, )
	
	# ── Step 3: Gate validation ─────────────────────────────────────────
	try:
		gate_result: GateResult=gate_service.validate_and_route(message)
	except GateValidationError as e:
		logger.error("Gate validation failed", component="RouterLambda", document_id=message.document_id,
			error_code=e.details.get("error_code") if e.details else None, error=str(e), )
		return {"document_id": message.document_id, "status": "error", "reason": str(e), "retryable": False, }
	except Exception as e:
		logger.error("Gate validation error (transient)", component="RouterLambda", document_id=message.document_id,
			error=str(e), )
		return {"document_id": message.document_id, "status": "error", "reason": f"Gate error: {e}", "retryable": True,
			# Retry on transient errors
		}
	
	# ── Step 4: Handle gate result ──────────────────────────────────────
	if gate_result.action=="skip":
		logger.info("Gate skipped document", component="RouterLambda", document_id=message.document_id,
			reason=gate_result.reason, )
		return {"document_id": message.document_id, "status": "skipped", "reason": gate_result.reason, }
	
	if gate_result.action=="reject":
		logger.warning("Gate rejected document", component="RouterLambda", document_id=message.document_id,
			reason=gate_result.reason, )
		return {"document_id": message.document_id, "status": "rejected", "reason": gate_result.reason, }
	
	if gate_result.action=="requeue":
		logger.info("Gate requested requeue (rate limited)", component="RouterLambda", document_id=message.document_id,
			reason=gate_result.reason, )
		return {"document_id": message.document_id, "status": "error", "reason": gate_result.reason, "retryable": True,
			# SQS will retry
		}
	
	# ── Step 5: Forward to Worker SQS ───────────────────────────────────
	if gate_result.action=="process":
		try:
			_forward_to_worker(sqs_client=sqs_client, queue_url=worker_queue_url, message=message, )
			
			logger.info("Forwarded to Worker queue", component="RouterLambda", document_id=message.document_id, )
			
			return {"document_id": message.document_id, "status": "forwarded", }
		
		except Exception as e:
			logger.error("Failed to forward to Worker queue", component="RouterLambda", document_id=message.document_id,
				error=str(e), )
			return {"document_id": message.document_id, "status": "error", "reason": f"SQS forward failed: {e}",
				"retryable": True, }
	
	# Unknown action
	return {"document_id": message.document_id, "status": "error",
		"reason": f"Unknown gate action: {gate_result.action}", "retryable": False, }


def _forward_to_worker(sqs_client, queue_url: str, message: DocumentProcessingMessage):
	"""
	Forward validated message to Worker SQS queue.
	
	Uses message deduplication based on document_id to prevent duplicates.
	"""
	sqs_client.send_message(QueueUrl=queue_url, MessageBody=message.model_dump_json(),
		MessageGroupId=message.business_id,  # FIFO: group by business
		MessageDeduplicationId=f"{message.document_id}_{message.action}", )