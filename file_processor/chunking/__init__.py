# file_processor/chunking/__init__.py
"""
Chunking Domain — Split text into RAG-ready chunks.

Implementations of ChunkerProtocol:
  - DocumentChunker: Header-based + recursive fallback

To add a new chunker: create a new file here, implement ChunkerProtocol,
and register it in the WorkerContainer DI config.
"""

from file_processor.chunking.document_chunker import DocumentChunker

__all__=["DocumentChunker", ]
