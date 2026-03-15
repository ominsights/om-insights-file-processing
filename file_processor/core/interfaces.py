# file_processor/core/interfaces.py
"""
Core Protocol Interfaces for Document Processing Pipeline.

These define contracts for all pipeline components:
- Parsing (LlamaParse, BasicText)
- Chunking (header-based, recursive)
- Embedding (Bedrock Titan)
- Vector Storage (MongoDB, S3 Vectors) — imported from shared_layer
- Gate (validation, rate limiting)

Architecture follows Context Engine pattern:
┌─────────────────────────────────────────────────────────────────────┐
│  core/interfaces.py (THIS FILE)                                     │
│  Pipeline component contracts - used by phases and DI container     │
│  ├── ParserProtocol, ChunkerProtocol, EmbedderProtocol              │
│  ├── VectorStoreProtocol (from shared_layer - MongoDB, S3 Vectors)  │
│  ├── GateProtocol (validation, limits, rate limiting)               │
│  └── DocumentProcessorProtocol (orchestrates full pipeline)         │
└─────────────────────────────────────────────────────────────────────┘
"""

from typing import Protocol, List, Dict, Any, Optional, runtime_checkable

from file_processor.model.document_models import (DocumentProcessingContext, DocumentProcessingMessage, DocumentChunk,
												  DocumentProcessingResult, GateResult, )

# Import VectorStoreProtocol from shared_layer (used by all OmInsights services)
from shared_layer.repository import VectorStoreProtocol


# ═══════════════════════════════════════════════════════════════════════════
# PARSING PROTOCOLS
# ═══════════════════════════════════════════════════════════════════════════

@runtime_checkable
class ParserProtocol(Protocol):
	"""Protocol for document parsing implementations.
	
	Implementations:
	- LlamaParseParser: High-quality Markdown from PDFs (primary)
	- BasicTextParser: PyMuPDF/python-docx fallback
	"""
	
	def parse(self, file_bytes: bytes, filename: str) -> str:
		"""Parse document bytes into clean text/Markdown.
		
		Args:
			file_bytes: Raw file content from S3.
			filename: Original filename (for format detection).
			
		Returns:
			Clean text or Markdown representation.
			
		Raises:
			ParsingError: If parsing fails.
		"""
		...


# ═══════════════════════════════════════════════════════════════════════════
# CHUNKING PROTOCOLS
# ═══════════════════════════════════════════════════════════════════════════

@runtime_checkable
class ChunkerProtocol(Protocol):
	"""Protocol for text chunking implementations.
	
	Implementations:
	- HeaderBasedChunker: Splits on ## headers (primary)
	- RecursiveChunker: Token-based splitting (fallback)
	"""
	
	def chunk(self, text: str) -> List[DocumentChunk]:
		"""Split text into chunks for embedding.
		
		Args:
			text: Clean text/Markdown from parser.
			
		Returns:
			List of DocumentChunk with positions and metadata.
			
		Raises:
			ChunkingError: If chunking fails.
		"""
		...


# ═══════════════════════════════════════════════════════════════════════════
# EMBEDDING PROTOCOLS
# ═══════════════════════════════════════════════════════════════════════════

@runtime_checkable
class EmbedderProtocol(Protocol):
	"""Protocol for embedding generation.
	
	Implementations:
	- BedrockEmbeddingAdapter: Amazon Titan v2 (1024-dim)
	"""
	
	def embed_batch(self, texts: List[str]) -> List[List[float]]:
		"""Generate embeddings for a batch of texts.
		
		Args:
			texts: List of text chunks to embed.
			
		Returns:
			List of embedding vectors (1024-dim for Titan v2).
			
		Raises:
			EmbeddingError: If embedding generation fails.
		"""
		...


# ═══════════════════════════════════════════════════════════════════════════
# VECTOR STORAGE PROTOCOLS
# ═══════════════════════════════════════════════════════════════════════════

# VectorStoreProtocol is imported from shared_layer.repository
# Re-export for backward compatibility and local documentation
#
# Implementations:
# - MongoDBVectorStore: Primary store (Phase 1-3)
# - S3VectorsStore: Cost-optimized store (from shared_layer.aws.adapters)
#
# Per ARCHITECTURE.md migration strategy:
# - Phase 1: Dual-write (MongoDB + S3 Vectors stub)
# - Phase 2: Dual-read (validate S3 Vectors)
# - Phase 3: Cutover (S3 Vectors primary)
# - Phase 4: Cleanup (remove MongoDB embeddings)
#
# See shared_layer/repository/vector_store_protocol.py for full documentation


# ═══════════════════════════════════════════════════════════════════════════
# GATE PROTOCOLS
# ═══════════════════════════════════════════════════════════════════════════

@runtime_checkable
class GateProtocol(Protocol):
	"""Protocol for request validation gate.
	
	Validates requests before processing:
	- Duplicate detection
	- Storage/document limits
	- File existence
	- Rate limiting
	"""
	
	def validate_and_route(self, message: DocumentProcessingMessage) -> GateResult:
		"""Validate a document processing request.
		
		Args:
			message: SQS message from Business Service.
			
		Returns:
			GateResult with action (process/skip/reject/requeue) and reason.
		"""
		...


# ═══════════════════════════════════════════════════════════════════════════
# DOCUMENT PROCESSOR PROTOCOLS
# ═══════════════════════════════════════════════════════════════════════════

@runtime_checkable
class DocumentProcessorProtocol(Protocol):
	"""Protocol for the main document processing pipeline.
	
	Orchestrates: Download → Parse → Chunk → Embed → Store → Update
	"""
	
	def process(self, context: DocumentProcessingContext) -> DocumentProcessingResult:
		"""Run the full document processing pipeline.
		
		Args:
			context: All metadata about the document being processed.
			
		Returns:
			DocumentProcessingResult with status, chunks_count, errors.
		"""
		...