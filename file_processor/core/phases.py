# file_processor/core/phases.py
"""
Pipeline Phase Protocols for Document Processing.

The document processing pipeline is organized into discrete phases:

┌─────────────────────────────────────────────────────────────────────────────┐
│                         DOCUMENT PROCESSING PHASES                           │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                              │
│  GATE PHASE          PARSE PHASE         CHUNK PHASE                        │
│  ┌─────────────┐     ┌─────────────┐     ┌─────────────┐                   │
│  │ Validate    │────▶│ Download S3 │────▶│ Split text  │                   │
│  │ Dedupe      │     │ Parse doc   │     │ into chunks │                   │
│  │ Rate limit  │     │ → Markdown  │     │             │                   │
│  └─────────────┘     └─────────────┘     └──────┬──────┘                   │
│                                                 │                           │
│  UPDATE PHASE        STORE PHASE         EMBED PHASE                        │
│  ┌─────────────┐     ┌─────────────┐     ┌──────▼──────┐                   │
│  │ MongoDB     │◀────│ MongoDB     │◀────│ Bedrock     │                   │
│  │ status=done │     │ S3 Vectors  │     │ Titan v2    │                   │
│  └─────────────┘     └─────────────┘     └─────────────┘                   │
│                                                                              │
└─────────────────────────────────────────────────────────────────────────────┘

Each phase:
- Has a single responsibility
- Returns a typed result
- Can be tested independently
- Logs its own metrics
"""

from typing import Protocol, List, Dict, Any, Optional, runtime_checkable
from dataclasses import dataclass

from file_processor.model.document_models import (
    DocumentProcessingContext,
    DocumentProcessingMessage,
    DocumentChunk,
    GateResult,
)


# ═══════════════════════════════════════════════════════════════════════════
# PHASE RESULT MODELS
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class ParsePhaseResult:
    """Result from the parse phase."""
    document_id: str
    parsed_text: str
    char_count: int
    parse_time_ms: float
    parser_used: str  # "llamaparse" or "basic"


@dataclass
class ChunkPhaseResult:
    """Result from the chunk phase."""
    document_id: str
    chunks: List[DocumentChunk]
    chunk_count: int
    chunk_time_ms: float
    strategy_used: str  # "header_based" or "recursive"


@dataclass
class EmbedPhaseResult:
    """Result from the embed phase."""
    document_id: str
    chunks: List[DocumentChunk]  # Now with embeddings
    embed_time_ms: float
    model_used: str
    dimensions: int


@dataclass
class StorePhaseResult:
    """Result from the store phase."""
    document_id: str
    vectors_stored: int
    stores_written: List[str]  # ["mongodb", "s3_vectors"]
    store_time_ms: float


# ═══════════════════════════════════════════════════════════════════════════
# PHASE PROTOCOLS
# ═══════════════════════════════════════════════════════════════════════════

@runtime_checkable
class GatePhaseProtocol(Protocol):
    """Gate phase - validates requests before processing."""

    def execute(self, message: DocumentProcessingMessage) -> GateResult:
        """Execute gate validation.
        
        Checks:
        - Duplicate detection (already processing/completed)
        - Storage limits (user quota)
        - File existence (S3)
        - Rate limiting (concurrent processing cap)
        
        Args:
            message: SQS message from Business Service.
            
        Returns:
            GateResult with action and reason.
        """
        ...


@runtime_checkable
class ParsePhaseProtocol(Protocol):
    """Parse phase - downloads and parses document."""

    def execute(self, context: DocumentProcessingContext) -> ParsePhaseResult:
        """Execute parse phase.
        
        Steps:
        1. Download raw file from S3
        2. Parse to clean Markdown (LlamaParse or fallback)
        
        Args:
            context: Document processing context.
            
        Returns:
            ParsePhaseResult with parsed text.
            
        Raises:
            ParsingError: If parsing fails.
        """
        ...


@runtime_checkable
class ChunkPhaseProtocol(Protocol):
    """Chunk phase - splits text into chunks."""

    def execute(
        self,
        context: DocumentProcessingContext,
        parsed_text: str,
    ) -> ChunkPhaseResult:
        """Execute chunk phase.
        
        Steps:
        1. Try header-based chunking (## splits)
        2. Fall back to recursive if no headers
        
        Args:
            context: Document processing context.
            parsed_text: Clean text from parse phase.
            
        Returns:
            ChunkPhaseResult with chunks.
            
        Raises:
            ChunkingError: If chunking fails.
        """
        ...


@runtime_checkable
class EmbedPhaseProtocol(Protocol):
    """Embed phase - generates embeddings for chunks."""

    def execute(
        self,
        context: DocumentProcessingContext,
        chunks: List[DocumentChunk],
    ) -> EmbedPhaseResult:
        """Execute embed phase.
        
        Steps:
        1. Batch chunks for efficiency
        2. Call Bedrock Titan v2 for embeddings
        3. Attach embeddings to chunks
        
        Args:
            context: Document processing context.
            chunks: Chunks from chunk phase.
            
        Returns:
            EmbedPhaseResult with embedded chunks.
            
        Raises:
            EmbeddingError: If embedding fails.
        """
        ...


@runtime_checkable
class StorePhaseProtocol(Protocol):
    """Store phase - writes to vector stores."""

    def execute(
        self,
        context: DocumentProcessingContext,
        chunks: List[DocumentChunk],
    ) -> StorePhaseResult:
        """Execute store phase.
        
        Steps:
        1. Build vector documents
        2. Write to all configured stores (dual-write)
        3. Write reference files to S3
        
        Args:
            context: Document processing context.
            chunks: Embedded chunks from embed phase.
            
        Returns:
            StorePhaseResult with storage info.
            
        Raises:
            VectorStoreError: If storage fails.
        """
        ...
