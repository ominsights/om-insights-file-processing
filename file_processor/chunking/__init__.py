# file_processor/chunking/__init__.py
"""
Chunking Domain — Split text into RAG-ready chunks.

Implementations of ChunkerProtocol:
  - DocumentChunker: Header-based + recursive fallback

To add a new chunker: create a new file here, implement ChunkerProtocol,
and wire it through file_processor/lambdas/worker/container.py or a worker factory.
"""

from file_processor.chunking.document_chunker import DocumentChunker

__all__=["DocumentChunker", ]
