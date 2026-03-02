# file_processor/services/impl/document_worker_service_impl.py
"""
Document Worker Service — processes documents from validated SQS messages.

Follows the WorkerService ABC pattern.
Receives messages that have already passed the Gate Lambda validation.
"""
import os
from typing import Dict

from file_processor.data_formatters.processors.document.document_processor import DocumentProcessor
from file_processor.model.document_models import DocumentProcessingMessage, DocumentProcessingContext
from file_processor.services.worker_service.worker_service import WorkerService
from shared_layer.logging import StructuredLogger

logger=StructuredLogger.get_logger("document-worker")


class DocumentWorkerServiceImpl(WorkerService):
	"""WorkerService implementation for document RAG processing."""
	
	def __init__(self, document_processor: DocumentProcessor):
		self.document_processor=document_processor
	
	def process_data(self, message: DocumentProcessingMessage) -> Dict:
		"""
		Process a document from a validated SQS message.

		Args:
			message: Validated DocumentProcessingMessage (already passed gate).

		Returns:
			Dict with processing result.
		"""
		logger.info("Worker processing document", component="DocumentWorkerService", document_id=message.document_id,
					filename=message.filename, action=message.action)
		
		# Build processing context
		file_format=os.path.splitext(message.filename)[1].lstrip(".").lower()
		context=DocumentProcessingContext(document_id=message.document_id, user_id=message.user_id,
										  business_id=message.business_id, filename=message.filename,
										  mime_type=message.mime_type, file_format=file_format,
										  s3_bucket=message.s3_bucket, s3_key=message.s3_key,
										  file_size=message.file_size, vertical=message.vertical,
										  metadata=message.metadata, )
		
		# Run processing pipeline
		result=self.document_processor.process(context)
		
		if result.status=="completed":
			logger.info("Worker completed", component="DocumentWorkerService", document_id=result.document_id,
						chunks_count=result.chunks_count)
		else:
			logger.warning("Worker failed", component="DocumentWorkerService", document_id=result.document_id,
						   error=result.error_message)
		
		return result.dict()