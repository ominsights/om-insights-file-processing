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
from shared_layer.logging.logger import Logger

logger = Logger()


class DocumentWorkerServiceImpl(WorkerService):
    """WorkerService implementation for document RAG processing."""

    def __init__(self, document_processor: DocumentProcessor):
        self.document_processor = document_processor

    def process_data(self, message: DocumentProcessingMessage) -> Dict:
        """
        Process a document from a validated SQS message.

        Args:
            message: Validated DocumentProcessingMessage (already passed gate).

        Returns:
            Dict with processing result.
        """
        logger.info(f"Worker processing: {message.filename} "
                    f"(doc_id={message.document_id}, action={message.action})")

        # Build processing context
        file_format = os.path.splitext(message.filename)[1].lstrip(".").lower()
        context = DocumentProcessingContext(
            document_id=message.document_id,
            user_id=message.user_id,
            business_id=message.business_id,
            filename=message.filename,
            mime_type=message.mime_type,
            file_format=file_format,
            s3_bucket=message.s3_bucket,
            s3_key=message.s3_key,
            file_size=message.file_size,
            vertical=message.vertical,
            metadata=message.metadata,
        )

        # Run processing pipeline
        result = self.document_processor.process(context)

        if result.processing_status == "completed":
            logger.info(f"Processed {result.chunks_count} chunks from {result.filename}")
        else:
            logger.warning(f"Processing failed: {result.error_message}")

        return result.dict()
