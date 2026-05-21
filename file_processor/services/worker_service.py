# file_processor/services/worker_service.py
"""
Worker Service — Document processing pipeline orchestration.

All business logic for the Worker Lambda lives here.
The handler only does: event parsing → service.process_record() → batch failures.

Responsibilities:
  1. Parse SQS message body (JSON)
  2. Validate with Pydantic (DocumentProcessingMessage)
  3. Build DocumentProcessingContext
  4. Delegate to DocumentProcessor.process()
  5. Error classification (retryable vs non-retryable)
"""
from typing import Any, Dict

from pydantic import ValidationError

from file_processor.contracts.document_processor import DocumentProcessorProtocol
from file_processor.contracts.record_processor import RecordProcessorProtocol
from file_processor.exceptions import (ParsingError, ChunkingError, EmbeddingError, VectorStoreError,
									   FileProcessorException, )
from file_processor.models.document import (DocumentProcessingMessage, DocumentProcessingContext, )
from shared_layer.lambda_runtime import parse_record_body
from shared_layer.logging import StructuredLogger

logger=StructuredLogger.get_logger("worker-service")

# ── Retryability Patterns ───────────────────────────────────────────────────

_NON_RETRYABLE=[
	"invalid",
	"corrupt",
	"unsupported",
	"authentication",
	"unauthorized",
	"forbidden",
	"not found",
	"empty text",
	"no chunks",
	"empty vector",
	"different number of vectors",
	"inconsistent vector dimensions",
]

_RETRYABLE=["timeout", "connection", "rate limit", "throttl", "temporary", "service unavailable", "503", "504", "429", ]


def is_retryable_error(error: Exception) -> bool:
	"""Classify an error as retryable or non-retryable.

	Retryable: network/connection, rate limiting, temporary unavailability.
	Non-retryable: invalid format, parsing, authentication.
	Default: retry for unknown errors.
	"""
	error_str=str(error).lower()
	
	for pattern in _NON_RETRYABLE:
		if pattern in error_str:
			return False
	
	for pattern in _RETRYABLE:
		if pattern in error_str:
			return True
	
	return True  # Default: retry for unknown errors


def extract_file_format(filename: str) -> str:
	"""Extract file extension from filename."""
	if "." in filename:
		return filename.rsplit(".", 1)[-1].lower()
	return "unknown"


class WorkerService(RecordProcessorProtocol):
	"""Business logic for the Worker Lambda.

	Wired by file_processor/lambdas/worker/container.py with document_processor.
	Handler calls process_record() for each SQS record.
	"""
	
	def __init__(self, document_processor: DocumentProcessorProtocol):
		"""
		Args:
			document_processor: Pipeline orchestrator (parse → chunk → embed → store).
		"""
		self.document_processor=document_processor
	
	def process_record(self, record: dict) -> Dict[str, Any]:
		"""Process one SQS record through the full pipeline.

		Steps:
		  1. Parse JSON from SQS body
		  2. Validate with Pydantic (DocumentProcessingMessage)
		  3. Build processing context
		  4. Run pipeline via DocumentProcessor.process()
		  5. Classify errors for retryability

		Returns:
			Dict with document_id, status, chunks_count, and error details.
		"""
		message_id=record.get("messageId", "unknown")
		document_id=None
		
		# ── Step 1: Parse SQS body ──────────────────────────────────────
		try:
			sqs_body = parse_record_body(record)
		except ValueError as e:
			logger.error("Invalid SQS record", component="WorkerService", message_id=message_id, error=str(e))
			return {"message_id": message_id, "status": "failed", "reason": f"Invalid SQS record: {e}",
					"retryable": False}
		
		# ── Step 2: Pydantic validation ─────────────────────────────────
		try:
			message=DocumentProcessingMessage(**sqs_body)
			document_id=message.document_id
		except ValidationError as ve:
			logger.error("Message validation failed", component="WorkerService", message_id=message_id,
						 errors=ve.errors())
			return {"message_id": message_id, "status": "failed", "reason": "Invalid message format",
					"details": ve.errors(), "retryable": False}
		
		logger.info("Processing document", component="WorkerService", document_id=document_id,
					filename=message.filename, file_size=message.file_size)
		
		# ── Step 3: Build context ───────────────────────────────────────
		context=DocumentProcessingContext(document_id=message.document_id, user_id=message.user_id,
										  business_id=message.business_id, filename=message.filename,
										  mime_type=message.mime_type,
										  file_format=extract_file_format(message.filename),
										  s3_bucket=message.s3_bucket, s3_key=message.s3_key,
										  file_size=message.file_size, vertical=message.vertical,
										  metadata=message.metadata, processing_mode=message.processing_mode, )
		
		# ── Step 4: Run pipeline ────────────────────────────────────────
		return self._run_pipeline(context, document_id)
	
	def _run_pipeline(self, context: DocumentProcessingContext, document_id: str) -> Dict[str, Any]:
		"""Execute pipeline and handle errors with proper classification."""
		try:
			result=self.document_processor.process(context)

			if result.status == "failed":
				reason = result.error_message or "processing failed"
				retryable = is_retryable_error(Exception(reason))
				logger.error("Document processing returned failed result", component="WorkerService",
							 document_id=document_id, reason=reason, retryable=retryable)
				return {
					"document_id": document_id,
					"status": "failed",
					"chunks_count": result.chunks_count,
					"reason": reason,
					"retryable": retryable,
				}
			
			logger.info("Document processed successfully", component="WorkerService", document_id=document_id,
						chunks_count=result.chunks_count)
			
			return {"document_id": document_id, "status": result.status, "chunks_count": result.chunks_count}
		
		except ParsingError as e:
			return self._handle_error(document_id, e, stage="parsing", retryable=False,
									  parser=e.details.get("parser") if e.details else None)
		
		except ChunkingError as e:
			return self._handle_error(document_id, e, stage="chunking", retryable=False)
		
		except EmbeddingError as e:
			return self._handle_error(document_id, e, stage="embedding",
									  model_id=e.details.get("model_id") if e.details else None)
		
		except VectorStoreError as e:
			return self._handle_error(document_id, e, stage="storage",
									  store_type=e.details.get("store_type") if e.details else None)
		
		except FileProcessorException as e:
			return self._handle_error(document_id, e, stage=e.stage)
		
		except Exception as e:
			return self._handle_error(document_id, e)
	
	def _handle_error(self, document_id: str, error: Exception, stage: str = "unknown", retryable: bool | None = None,
					  **extra_context) -> Dict[str, Any]:
		"""Centralized error handling with logging and retryability classification."""
		if retryable is None:
			retryable=is_retryable_error(error)
		
		log_kwargs={"component": "WorkerService", "document_id": document_id, "stage": stage, "error": str(error),
					**extra_context}
		
		logger.error(f"Pipeline failed at {stage}", **log_kwargs)
		
		return {"document_id": document_id, "status": "failed", "reason": str(error), "stage": stage,
				"retryable": retryable}
