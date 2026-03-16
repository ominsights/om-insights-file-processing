# file_processor/core/processor_protocol.py
"""Protocol for the main document processing pipeline."""

from typing import Protocol, runtime_checkable

from file_processor.models.document import DocumentProcessingContext, DocumentProcessingResult


@runtime_checkable
class DocumentProcessorProtocol(Protocol):
	"""Full RAG pipeline: Download → Parse → Chunk → Embed → Store → Update.

	Implementations: DocumentProcessor.
	"""
	
	def process(self, context: DocumentProcessingContext) -> DocumentProcessingResult: ...
