"""Processing orchestration.

The DocumentProcessor orchestrates the full RAG pipeline:
  Download → Parse → Chunk → Embed → Stage → Reference → Publish → Status
"""
from file_processor.processing.document_processor import DocumentProcessor

__all__=["DocumentProcessor", ]
