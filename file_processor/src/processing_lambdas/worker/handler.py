# file_processor/src/processing_lambdas/worker/handler.py
"""
Worker Lambda — Document Processing Pipeline Entry Point.

This Lambda is triggered by SQS messages from the Router Lambda.
It performs the heavy processing: parse → chunk → embed → store.

Flow:
  1. SQS delivers validated message(s) from Router
  2. Download document from S3
  3. Parse document (LlamaParse or BasicText fallback)
  4. Chunk text (header-based + recursive)
  5. Generate embeddings (Bedrock Titan v2)
  6. Store vectors (MongoDB + S3 Vectors dual-write)
  7. Update document status in MongoDB

Architecture (from FILE_PROCESSING_DESIGN_DECISION.md):
┌─────────────────────────────────────────────────────────────────────────────┐
│  ┌─────────────┐                                                            │
│  │  Worker SQS │  ← Router Lambda sends validated messages here             │
│  └──────┬──────┘                                                            │
│         │                                                                    │
│         ▼                                                                    │
│  ┌─────────────────────────────────────┐                                    │
│  │         WORKER LAMBDA (this file)   │                                    │
│  │  • Download from S3                 │  ← Heavy processing                │
│  │  • Parse (LlamaParse)               │                                    │
│  │  • Chunk (header-based)             │                                    │
│  │  • Embed (Bedrock Titan)            │                                    │
│  │  • Store (S3 Vectors + MongoDB)     │                                    │
│  └─────────────────────────────────────┘                                    │
└─────────────────────────────────────────────────────────────────────────────┘

Lambda Specs (from design doc):
  - Memory: 1024 MB
  - Timeout: 5 min
  - Concurrency: 20
"""
import json

from dependency_injector.wiring import inject, Provide
from pydantic import ValidationError

from file_processor.core.interfaces import DocumentProcessorProtocol
from file_processor.exceptions import (ParsingError, ChunkingError, EmbeddingError, VectorStoreError,
									   FileProcessorException, )
from file_processor.model.document_models import (DocumentProcessingMessage, DocumentProcessingContext, )
from file_processor.src.processing_lambdas.worker.container import (WorkerContainer, validate_worker_configuration, )
from shared_layer.logging import StructuredLogger

# ── Module-level init (runs once per Lambda cold start) ─────────────────────
container=WorkerContainer()
validate_worker_configuration(container)
container.wire(modules=[__name__])

logger=StructuredLogger.get_logger("worker-lambda")


# ── Lambda Handler ──────────────────────────────────────────────────────────

@inject
def lambda_handler(event, context,
		document_processor: DocumentProcessorProtocol = Provide[WorkerContainer.document_processor], ):
	"""
	Worker Lambda — processes documents through the full pipeline.
	
	Args:
		event: SQS event with Records array (from Router Lambda)
		context: Lambda context
		document_processor: Injected processor for document pipeline
		
	Returns:
		Dict with processing results and batch item failures for partial retry
	"""
	try:
		records=event.get("Records", [])
		logger.info("Worker Lambda invoked", component="WorkerLambda", record_count=len(records), )
		
		if not records:
			return {"status": "NoRecords", "message": "No SQS records in event"}
		
		# Process each record
		results=[]
		batch_item_failures=[]
		
		for record in records:
			result=_process_record(record=record, document_processor=document_processor, )
			results.append(result)
			
			# Track failures for SQS partial batch response
			if result.get("status")=="failed" and result.get("retryable", False):
				batch_item_failures.append({"itemIdentifier": record.get("messageId")})
		
		# Summary
		successful=sum(1 for r in results if r.get("status")=="completed")
		failed=sum(1 for r in results if r.get("status")=="failed")
		
		logger.info("Worker Lambda complete", component="WorkerLambda", total=len(results), successful=successful,
			failed=failed, )
		
		return {"status": "Completed", "records_processed": len(results), "successful": successful, "failed": failed,
			"batchItemFailures": batch_item_failures, "results": results, }
	
	except Exception as e:
		logger.error("Worker Lambda failed", component="WorkerLambda", error=str(e))
		# Return all records as failures for retry
		return {"status": "Error", "message": str(e),
			"batchItemFailures": [{"itemIdentifier": r.get("messageId")} for r in event.get("Records", [])]}


# ── Record Processing ───────────────────────────────────────────────────────

def _process_record(record: dict, document_processor: DocumentProcessorProtocol, ) -> dict:
	"""
	Process one SQS record through the full pipeline.
	
	Steps:
	  1. Parse JSON from SQS body
	  2. Validate with Pydantic (DocumentProcessingMessage)
	  3. Build processing context
	  4. Run pipeline: download → parse → chunk → embed → store
		 (DocumentProcessor handles status updates internally)
	
	Returns:
		Dict with document_id, status, chunks_count, and any error details.
	"""
	message_id=record.get("messageId", "unknown")
	document_id=None
	
	# ── Step 1: Parse SQS message body ──────────────────────────────────
	try:
		sqs_body=json.loads(record["body"])
	except (json.JSONDecodeError, KeyError) as e:
		logger.error("Invalid SQS record", component="WorkerLambda", message_id=message_id, error=str(e), )
		return {"message_id": message_id, "status": "failed", "reason": f"Invalid SQS record: {e}",
			"retryable": False, }
	
	# ── Step 2: Validate with Pydantic ──────────────────────────────────
	try:
		message=DocumentProcessingMessage(**sqs_body)
		document_id=message.document_id
	except ValidationError as ve:
		logger.error("Message validation failed", component="WorkerLambda", message_id=message_id, errors=ve.errors(), )
		return {"message_id": message_id, "status": "failed", "reason": "Invalid message format",
			"details": ve.errors(), "retryable": False, }
	
	logger.info("Processing document", component="WorkerLambda", document_id=document_id, filename=message.filename,
		file_size=message.file_size, )
	
	# ── Step 3: Build processing context ────────────────────────────────
	context=DocumentProcessingContext(document_id=message.document_id, user_id=message.user_id,
		business_id=message.business_id, filename=message.filename, mime_type=message.mime_type,
		file_format=_extract_file_format(message.filename), s3_bucket=message.s3_bucket, s3_key=message.s3_key,
		file_size=message.file_size, vertical=message.vertical, metadata=message.metadata, )
	
	# ── Step 4: Run processing pipeline ─────────────────────────────────
	# DocumentProcessor handles status updates internally (completed/failed)
	try:
		result=document_processor.process(context)
		
		logger.info("Document processed successfully", component="WorkerLambda", document_id=document_id,
			chunks_count=result.chunks_count, )
		
		return {"document_id": document_id, "status": result.status, "chunks_count": result.chunks_count, }
	
	except ParsingError as e:
		logger.error("Document parsing failed", component="WorkerLambda", document_id=document_id,
			parser=e.details.get("parser") if e.details else None, error=str(e), )
		return {"document_id": document_id, "status": "failed", "reason": str(e), "stage": "parsing",
			"retryable": False,  # Parsing errors are usually not retryable
		}
	
	except ChunkingError as e:
		logger.error("Document chunking failed", component="WorkerLambda", document_id=document_id, error=str(e), )
		return {"document_id": document_id, "status": "failed", "reason": str(e), "stage": "chunking",
			"retryable": False, }
	
	except EmbeddingError as e:
		logger.error("Embedding generation failed", component="WorkerLambda", document_id=document_id,
			model_id=e.details.get("model_id") if e.details else None, error=str(e), )
		return {"document_id": document_id, "status": "failed", "reason": str(e), "stage": "embedding",
			"retryable": _is_retryable_error(e), }
	
	except VectorStoreError as e:
		logger.error("Vector storage failed", component="WorkerLambda", document_id=document_id,
			store_type=e.details.get("store_type") if e.details else None, error=str(e), )
		return {"document_id": document_id, "status": "failed", "reason": str(e), "stage": "storage",
			"retryable": _is_retryable_error(e), }
	
	except FileProcessorException as e:
		logger.error("Document processing failed", component="WorkerLambda", document_id=document_id, stage=e.stage,
			error=str(e), )
		return {"document_id": document_id, "status": "failed", "reason": str(e), "stage": e.stage,
			"retryable": _is_retryable_error(e), }
	
	except Exception as e:
		logger.error("Unexpected error during processing", component="WorkerLambda", document_id=document_id,
			error=str(e), )
		return {"document_id": document_id, "status": "failed", "reason": str(e), "retryable": _is_retryable_error(e), }


# ── Helper Functions ────────────────────────────────────────────────────────

def _extract_file_format(filename: str) -> str:
	"""Extract file format from filename."""
	if "." in filename:
		return filename.rsplit(".", 1)[-1].lower()
	return "unknown"


def _is_retryable_error(error: Exception) -> bool:
	"""Determine if an error is retryable.
	
	Retryable errors:
	- Network/connection errors
	- Rate limiting
	- Temporary service unavailability
	
	Non-retryable errors:
	- Invalid document format
	- Parsing errors (document is corrupt)
	- Authentication errors
	"""
	error_str=str(error).lower()
	
	# Non-retryable patterns
	non_retryable_patterns=["invalid", "corrupt", "unsupported", "authentication", "unauthorized", "forbidden",
		"not found", ]
	
	for pattern in non_retryable_patterns:
		if pattern in error_str:
			return False
	
	# Retryable patterns
	retryable_patterns=["timeout", "connection", "rate limit", "throttl", "temporary", "service unavailable", "503",
		"504", "429", ]
	
	for pattern in retryable_patterns:
		if pattern in error_str:
			return True
	
	# Default: retry once for unknown errors
	return True