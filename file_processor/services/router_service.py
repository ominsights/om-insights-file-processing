# file_processor/services/router_service.py
"""
Router Service — Gate validation + SQS forwarding.

All business logic for the Router Lambda lives here.
The handler only does: event parsing → service.process_record() → batch failures.

Responsibilities:
  1. Parse SQS message body (JSON)
  2. Validate with Pydantic (DocumentProcessingMessage)
  3. Gate checks via GateProtocol (duplicates, limits, S3 exists)
  4. Interpret gate result (process/skip/reject/requeue)
  5. Forward valid messages to Worker SQS queue
"""
from typing import Any, Dict

from pydantic import ValidationError

from file_processor.contracts.gate import GateProtocol
from file_processor.contracts.record_processor import RecordProcessorProtocol
from file_processor.exceptions import GateValidationError
from file_processor.models.document import DocumentProcessingMessage, GateResult
from shared_layer.lambda_runtime import parse_record_body
from shared_layer.logging import StructuredLogger

logger=StructuredLogger.get_logger("router-service")


class RouterService(RecordProcessorProtocol):
	"""Business logic for the Router Lambda.

	Wired by file_processor/lambdas/router/container.py with gate_service and sqs_client.
	Handler calls process_record() for each SQS record.
	"""
	
	def __init__(self, gate_service: GateProtocol, sqs_client, worker_queue_url: str):
		"""
		Args:
			gate_service: Validates requests (duplicates, limits, S3 exists).
			sqs_client: boto3 SQS client (for forwarding to Worker queue).
			worker_queue_url: Worker SQS queue URL from config.
		"""
		self.gate_service=gate_service
		self.sqs_client=sqs_client
		self.worker_queue_url=worker_queue_url
	
	def process_record(self, record: dict) -> Dict[str, Any]:
		"""Process one SQS record through gate validation.

		Steps:
		  1. Parse JSON from SQS body
		  2. Validate with Pydantic (DocumentProcessingMessage)
		  3. Gate checks (duplicates, limits, rate limiting, S3 exists)
		  4. Handle gate result (process → forward, skip/reject → return)

		Returns:
			Dict with document_id, status, and any error details.
		"""
		message_id=record.get("messageId", "unknown")
		
		# ── Step 1: Parse SQS body ──────────────────────────────────────
		try:
			sqs_body = parse_record_body(record)
		except ValueError as e:
			logger.error("Invalid SQS record", component="RouterService", message_id=message_id, error=str(e))
			return {"message_id": message_id, "status": "error", "reason": f"Invalid SQS record: {e}",
					"retryable": False}
		
		# ── Step 2: Pydantic validation ─────────────────────────────────
		try:
			message=DocumentProcessingMessage(**sqs_body)
		except ValidationError as ve:
			logger.error("Message validation failed", component="RouterService", message_id=message_id,
						 errors=ve.errors())
			return {"message_id": message_id, "status": "error", "reason": "Invalid message format",
					"details": ve.errors(), "retryable": False}
		
		logger.info("Message validated", component="RouterService", document_id=message.document_id,
					action=message.action, filename=message.filename)
		
		# ── Step 3: Gate validation ─────────────────────────────────────
		try:
			gate_result: GateResult=self.gate_service.validate_and_route(message)
		except GateValidationError as e:
			logger.error("Gate validation failed", component="RouterService", document_id=message.document_id,
						 error_code=e.details.get("error_code") if e.details else None, error=str(e))
			return {"document_id": message.document_id, "status": "error", "reason": str(e), "retryable": False}
		except Exception as e:
			logger.error("Gate validation error (transient)", component="RouterService",
						 document_id=message.document_id, error=str(e))
			return {"document_id": message.document_id, "status": "error", "reason": f"Gate error: {e}",
					"retryable": True}
		
		# ── Step 4: Handle gate result ──────────────────────────────────
		return self._handle_gate_result(gate_result, message)
	
	def _handle_gate_result(self, gate_result: GateResult, message: DocumentProcessingMessage) -> Dict[str, Any]:
		"""Interpret gate result and take action."""
		doc_id=message.document_id
		
		if gate_result.action=="skip":
			logger.info("Gate skipped document", component="RouterService", document_id=doc_id,
						reason=gate_result.reason)
			return {"document_id": doc_id, "status": "skipped", "reason": gate_result.reason}
		
		if gate_result.action=="reject":
			logger.warning("Gate rejected document", component="RouterService", document_id=doc_id,
						   reason=gate_result.reason)
			return {"document_id": doc_id, "status": "rejected", "reason": gate_result.reason}
		
		if gate_result.action=="requeue":
			logger.info("Gate requested requeue", component="RouterService", document_id=doc_id,
						reason=gate_result.reason)
			return {"document_id": doc_id, "status": "error", "reason": gate_result.reason, "retryable": True}
		
		if gate_result.action=="process":
			return self._forward_to_worker(message)
		
		# Unknown action
		return {"document_id": doc_id, "status": "error", "reason": f"Unknown gate action: {gate_result.action}",
				"retryable": False}
	
	def _forward_to_worker(self, message: DocumentProcessingMessage) -> Dict[str, Any]:
		"""Forward validated message to Worker SQS queue."""
		try:
			dedup_id = message.idempotency_key or f"{message.document_id}_{message.action}"
			self.sqs_client.send_message(QueueUrl=self.worker_queue_url, MessageBody=message.model_dump_json(),
										 MessageGroupId=message.business_id,
										 MessageDeduplicationId=dedup_id, )
			logger.info("Forwarded to Worker queue", component="RouterService", document_id=message.document_id)
			return {"document_id": message.document_id, "status": "forwarded"}
		
		except Exception as e:
			logger.error("Failed to forward to Worker queue", component="RouterService",
						 document_id=message.document_id, error=str(e))
			return {"document_id": message.document_id, "status": "error", "reason": f"SQS forward failed: {e}",
					"retryable": True}
