# file_processor/core/phases.py
"""
Processing Phase Protocols for Document Pipeline.

Follows Context Engine's PRE-LLM / LLM / POST-LLM pattern.
For File Processing, we have:
  - GatePhase: Validation before processing
  - ProcessPhase: Parse → Chunk → Embed → Store
  - PostProcessPhase: Status updates, notifications

Architecture:
┌─────────────────────────────────────────────────────────────────────┐
│  GATE PHASE (Router Lambda)                                         │
│  ├── Validate message format                                        │
│  ├── Check duplicates (MongoDB)                                     │
│  ├── Check storage/document limits                                  │
│  ├── Verify S3 file exists                                          │
│  └── Check rate limits                                              │
├─────────────────────────────────────────────────────────────────────┤
│  PROCESS PHASE (Worker Lambda)                                      │
│  ├── Download from S3                                               │
│  ├── Parse (LlamaParse → BasicText fallback)                        │
│  ├── Chunk (LlamaIndex header-based → recursive fallback)           │
│  ├── Embed (Bedrock Titan v2)                                       │
│  └── Store (MongoDB + S3 Vectors dual-write)                        │
├─────────────────────────────────────────────────────────────────────┤
│  POST-PROCESS PHASE (async, non-blocking)                           │
│  ├── Update document status in MongoDB                              │
│  ├── Write reference files to S3                                    │
│  └── (Future) Send notifications                                    │
└─────────────────────────────────────────────────────────────────────┘
"""

from dataclasses import dataclass
from typing import Protocol, runtime_checkable, List

from file_processor.model.document_models import (DocumentProcessingMessage, DocumentProcessingContext,
												  DocumentProcessingResult, DocumentChunk, GateResult, )


# ═══════════════════════════════════════════════════════════════════════════
# PHASE RESULT DATACLASSES
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class ParsePhaseResult:
	"""Result of the parse phase."""
	document_id: str
	parsed_text: str
	char_count: int
	parse_time_ms: float
	parser_used: str


@dataclass
class ChunkPhaseResult:
	"""Result of the chunk phase."""
	document_id: str
	chunks: List[DocumentChunk]
	chunk_count: int
	chunk_time_ms: float
	strategy_used: str


@dataclass
class EmbedPhaseResult:
	"""Result of the embed phase."""
	document_id: str
	chunks: List[DocumentChunk]  # Chunks with embeddings attached
	embed_time_ms: float
	model_used: str
	dimensions: int


@dataclass
class StorePhaseResult:
	"""Result of the store phase."""
	document_id: str
	vectors_stored: int
	stores_written: List[str]  # Names of stores that succeeded
	store_time_ms: float


# ═══════════════════════════════════════════════════════════════════════════
# GATE PHASE PROTOCOL
# ═══════════════════════════════════════════════════════════════════════════

@runtime_checkable
class GatePhaseProtocol(Protocol):
	"""
	Gate phase validates requests before processing.
	
	Runs in Router Lambda (fast, cheap, stateless).
	Returns GateResult with action: process | skip | reject | requeue
	"""
	
	def execute(self, message: DocumentProcessingMessage) -> GateResult:
		"""
		Validate a document processing request.
		
		Args:
			message: SQS message from Business Service
			
		Returns:
			GateResult with action and reason
		"""
		...


# ═══════════════════════════════════════════════════════════════════════════
# PROCESS PHASE PROTOCOL
# ═══════════════════════════════════════════════════════════════════════════

@runtime_checkable
class ProcessPhaseProtocol(Protocol):
	"""
	Process phase runs the main pipeline.
	
	Runs in Worker Lambda (heavy processing).
	Steps: Download → Parse → Chunk → Embed → Store
	"""
	
	def execute(self, context: DocumentProcessingContext) -> DocumentProcessingResult:
		"""
		Run the full document processing pipeline.
		
		Args:
			context: Processing context with all metadata
			
		Returns:
			DocumentProcessingResult with status and chunks_count
		"""
		...


# ═══════════════════════════════════════════════════════════════════════════
# POST-PROCESS PHASE PROTOCOL
# ═══════════════════════════════════════════════════════════════════════════

@runtime_checkable
class PostProcessPhaseProtocol(Protocol):
	"""
	Post-process phase handles cleanup and notifications.
	
	Runs async (fire-and-forget) after main processing.
	"""
	
	def execute(self, context: DocumentProcessingContext, result: DocumentProcessingResult, chunks: List[DocumentChunk],
			parsed_text: str, ) -> None:
		"""
		Run post-processing tasks.
		
		Args:
			context: Processing context
			result: Processing result
			chunks: Generated chunks
			parsed_text: Extracted text
		"""
		...


# ═══════════════════════════════════════════════════════════════════════════
# PIPELINE ORCHESTRATOR PROTOCOL
# ═══════════════════════════════════════════════════════════════════════════

@runtime_checkable
class PipelineOrchestratorProtocol(Protocol):
	"""
	Orchestrates the full pipeline across phases.
	
	Coordinates Gate → Process → PostProcess flow.
	"""
	
	def run(self, message: DocumentProcessingMessage) -> DocumentProcessingResult:
		"""
		Run the complete pipeline.
		
		Args:
			message: SQS message from Business Service
			
		Returns:
			DocumentProcessingResult
		"""
		...