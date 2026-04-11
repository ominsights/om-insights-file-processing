# file_processor/core/chunker_protocol.py
"""Protocol for text chunking implementations."""

from typing import Protocol, List, runtime_checkable

from file_processor.models.document import DocumentChunk


@runtime_checkable
class ChunkerProtocol(Protocol):
	"""Split parsed text → list of DocumentChunks for embedding.

	Implementations: DocumentChunker (header-based + recursive fallback).
	"""
	
	def chunk(self, text: str) -> List[DocumentChunk]: ...
