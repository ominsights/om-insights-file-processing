# file_processor/service/document_processing_service.py
"""
Document Processing Service - Main orchestrator for the processing pipeline.

Coordinates the full document processing flow:
  Gate → Download → Parse → Chunk → Embed → Store → Update

Follows Context Engine's service pattern:
- Lean orchestration layer
- Delegates to specialized components
- Uses telemetry for observability
- Handles errors gracefully

Architecture:
┌─────────────────────────────────────────────────────────────────────────────┐
│                    DocumentProcessingService                                 │
│                                                                              │
│  ┌─────────┐   ┌─────────┐   ┌─────────┐   ┌─────────┐   ┌─────────┐       │
│  │  Gate   │──▶│  Parse  │──▶│  Chunk  │──▶│  Embed  │──▶│  Store  │       │
│  └─────────┘   └─────────┘   └─────────┘   └─────────┘   └─────────┘       │
│       │                                                        │            │
│       │                                                        ▼            │
│       │                                              ┌─────────────────┐    │
│       └─────────────────────────────────────────────▶│  Update Status  │    │
│                                                      └─────────────────┘    │
└─────────────────────────────────────────────────────────────────────────────┘
"""

from typing import List, Optional, Any
from datetime import datetime

from file_processor.core.interfaces import (
    ParserProtocol,
    ChunkerProtocol,
    EmbedderProtocol,
    VectorStoreProtocol,
    GateProtocol,
)
from file_processor.core.phases import (
    ParsePhaseResult,
    ChunkPhaseResult,
    EmbedPhaseResult,
    StorePhaseResult,
)
from file_processor.exceptions import (
    ParsingError,
    ChunkingError,
    EmbeddingError,
    VectorStoreError,
    GateValidationError,
)
from file_processor.model.document_models import (
    DocumentProcessingContext,
    DocumentProcessingMessage,
    DocumentProcessingResult,
    DocumentChunk,
    GateResult,
)
from file_processor.observability import TelemetryCoordinator
from shared_layer.logging import StructuredLogger

logger = StructuredLogger.get_logger("document-processing-service")


class DocumentProcessingService:
    """
    Main orchestrator for document processing pipeline.
    
    Coordinates all phases of document processing:
    1. Gate: Validate request (duplicates, limits, file existence)
    2. Parse: Download from S3 and parse to text/Markdown
    3. Chunk: Split text into chunks
    4. Embed: Generate embeddings via Bedrock Titan
    5. Store: Write to vector stores (MongoDB + S3 Vectors)
    6. Update: Update document status in MongoDB
    
    Usage:
        service = DocumentProcessingService(...)
        result = service.process(context)
    """
    
    def __init__(
        self,
        parser: ParserProtocol,
        chunker: ChunkerProtocol,
        embedder: EmbedderProtocol,
        vector_stores: List[VectorStoreProtocol],
        s3_adapter: Any,
        mongo_client: Any,
        gate_service: GateProtocol,
        telemetry: TelemetryCoordinator,
        config: Any,
    ):
        self.parser = parser
        self.chunker = chunker
        self.embedder = embedder
        self.vector_stores = vector_stores
        self.s3_adapter = s3_adapter
        self.mongo_client = mongo_client
        self.gate_service = gate_service
        self.telemetry = telemetry
        self.config = config
        
        # Get database name from config
        self._db_name = self._get_config_value("mongodb.database", "ominsights")
    
    def validate_request(self, message: DocumentProcessingMessage) -> GateResult:
        """
        Validate a document processing request.
        
        Checks:
        - Duplicate detection
        - Storage/document limits
        - File existence in S3
        - Rate limiting
        
        Args:
            message: SQS message from Business Service
            
        Returns:
            GateResult with action (process/skip/reject/requeue)
        """
        return self.gate_service.validate_and_route(message)
    
    def process(self, context: DocumentProcessingContext) -> DocumentProcessingResult:
        """
        Run the full document processing pipeline.
        
        Args:
            context: Document processing context with all metadata
            
        Returns:
            DocumentProcessingResult with status and chunk count
        """
        with self.telemetry.track_document(
            document_id=context.document_id,
            business_id=context.business_id,
            user_id=context.user_id,
            filename=context.filename,
            file_size_bytes=context.file_size,
        ) as tracker:
            try:
                # Update status to processing
                self._update_status(context.document_id, "processing")
                
                # Phase 1: Parse
                tracker.start_phase("parsing")
                parse_result = self._execute_parse_phase(context)
                tracker.end_phase("parsing", metadata={
                    "parser": parse_result.parser_used,
                    "char_count": parse_result.char_count,
                })
                
                # Phase 2: Chunk
                tracker.start_phase("chunking")
                chunk_result = self._execute_chunk_phase(context, parse_result.parsed_text)
                tracker.end_phase("chunking", metadata={
                    "strategy": chunk_result.strategy_used,
                    "chunk_count": chunk_result.chunk_count,
                })
                
                # Phase 3: Embed
                tracker.start_phase("embedding")
                embed_result = self._execute_embed_phase(context, chunk_result.chunks)
                tracker.end_phase("embedding", metadata={
                    "model": embed_result.model_used,
                    "dimensions": embed_result.dimensions,
                })
                
                # Phase 4: Store
                tracker.start_phase("storing")
                store_result = self._execute_store_phase(context, embed_result.chunks)
                tracker.end_phase("storing", metadata={
                    "vectors_stored": store_result.vectors_stored,
                    "stores": store_result.stores_written,
                })
                
                # Update status to completed
                self._update_status(
                    context.document_id,
                    "completed",
                    chunks_count=store_result.vectors_stored,
                )
                
                tracker.complete(status="success", chunks_count=store_result.vectors_stored)
                
                return DocumentProcessingResult(
                    document_id=context.document_id,
                    user_id=context.user_id,
                    filename=context.filename,
                    chunks_count=store_result.vectors_stored,
                    status="completed",
                )
                
            except (ParsingError, ChunkingError, EmbeddingError, VectorStoreError) as e:
                tracker.log_error(e, phase=e.stage if hasattr(e, 'stage') else "unknown")
                self._update_status(context.document_id, "failed", error=str(e))
                tracker.complete(status="failed")
                
                return DocumentProcessingResult(
                    document_id=context.document_id,
                    user_id=context.user_id,
                    filename=context.filename,
                    chunks_count=0,
                    status="failed",
                    error_message=str(e),
                )
                
            except Exception as e:
                tracker.log_error(e, phase="unknown")
                self._update_status(context.document_id, "failed", error=str(e))
                tracker.complete(status="failed")
                
                return DocumentProcessingResult(
                    document_id=context.document_id,
                    user_id=context.user_id,
                    filename=context.filename,
                    chunks_count=0,
                    status="failed",
                    error_message=f"Unexpected error: {str(e)}",
                )
    
    def _execute_parse_phase(self, context: DocumentProcessingContext) -> ParsePhaseResult:
        """Execute the parse phase: download and parse document."""
        import time
        start_time = time.time()
        
        try:
            # Download from S3
            file_bytes = self.s3_adapter.download_file(
                bucket=context.s3_bucket,
                key=context.s3_key,
            )
            
            # Parse to text/Markdown
            parsed_text = self.parser.parse(file_bytes, context.filename)
            
            parse_time = (time.time() - start_time) * 1000
            
            return ParsePhaseResult(
                document_id=context.document_id,
                parsed_text=parsed_text,
                char_count=len(parsed_text),
                parse_time_ms=parse_time,
                parser_used=type(self.parser).__name__.lower().replace("parser", ""),
            )
            
        except Exception as e:
            raise ParsingError(
                message=f"Failed to parse document: {str(e)}",
                filename=context.filename,
                parser=type(self.parser).__name__,
                cause=e,
                document_id=context.document_id,
            )
    
    def _execute_chunk_phase(
        self,
        context: DocumentProcessingContext,
        parsed_text: str,
    ) -> ChunkPhaseResult:
        """Execute the chunk phase: split text into chunks."""
        import time
        start_time = time.time()
        
        try:
            chunks = self.chunker.chunk(parsed_text)
            chunk_time = (time.time() - start_time) * 1000
            
            return ChunkPhaseResult(
                document_id=context.document_id,
                chunks=chunks,
                chunk_count=len(chunks),
                chunk_time_ms=chunk_time,
                strategy_used=self._get_config_value("chunking.strategy", "header_based"),
            )
            
        except Exception as e:
            raise ChunkingError(
                message=f"Failed to chunk document: {str(e)}",
                strategy=self._get_config_value("chunking.strategy", "header_based"),
                cause=e,
                document_id=context.document_id,
            )
    
    def _execute_embed_phase(
        self,
        context: DocumentProcessingContext,
        chunks: List[DocumentChunk],
    ) -> EmbedPhaseResult:
        """Execute the embed phase: generate embeddings for chunks."""
        import time
        start_time = time.time()
        
        try:
            # Extract text from chunks
            texts = [chunk.content for chunk in chunks]
            
            # Generate embeddings in batch
            embeddings = self.embedder.embed_batch(texts)
            
            # Attach embeddings to chunks
            for chunk, embedding in zip(chunks, embeddings):
                chunk.embedding = embedding
            
            embed_time = (time.time() - start_time) * 1000
            model_id = self._get_config_value("bedrock.model_id", "amazon.titan-embed-text-v2:0")
            dimensions = self._get_config_value("bedrock.dimensions", 1024)
            
            return EmbedPhaseResult(
                document_id=context.document_id,
                chunks=chunks,
                embed_time_ms=embed_time,
                model_used=model_id,
                dimensions=dimensions,
            )
            
        except Exception as e:
            raise EmbeddingError(
                message=f"Failed to generate embeddings: {str(e)}",
                model_id=self._get_config_value("bedrock.model_id", "unknown"),
                cause=e,
                document_id=context.document_id,
            )
    
    def _execute_store_phase(
        self,
        context: DocumentProcessingContext,
        chunks: List[DocumentChunk],
    ) -> StorePhaseResult:
        """Execute the store phase: write to vector stores."""
        import time
        start_time = time.time()
        
        stores_written = []
        
        try:
            # Build vector documents
            vectors = []
            for i, chunk in enumerate(chunks):
                vectors.append({
                    "id": f"{context.document_id}_chunk_{i}",
                    "vector": chunk.embedding,
                    "metadata": {
                        "document_id": context.document_id,
                        "business_id": context.business_id,
                        "user_id": context.user_id,
                        "filename": context.filename,
                        "chunk_index": chunk.chunk_index,
                        "content": chunk.content,
                        "heading": chunk.heading,
                        "page_number": chunk.page_number,
                        "vertical": context.vertical,
                    }
                })
            
            # Write to all configured stores (dual-write)
            index_name = f"{context.business_id}/documents"
            
            for store in self.vector_stores:
                try:
                    store.store_vectors(vectors, index_name)
                    stores_written.append(type(store).__name__)
                except Exception as e:
                    logger.warning(
                        f"Failed to write to {type(store).__name__}: {e}",
                        store=type(store).__name__,
                        document_id=context.document_id,
                    )
                    # Continue with other stores (dual-write resilience)
            
            if not stores_written:
                raise VectorStoreError(
                    message="Failed to write to any vector store",
                    document_id=context.document_id,
                )
            
            store_time = (time.time() - start_time) * 1000
            
            return StorePhaseResult(
                document_id=context.document_id,
                vectors_stored=len(vectors),
                stores_written=stores_written,
                store_time_ms=store_time,
            )
            
        except VectorStoreError:
            raise
        except Exception as e:
            raise VectorStoreError(
                message=f"Failed to store vectors: {str(e)}",
                cause=e,
                document_id=context.document_id,
            )
    
    def _update_status(
        self,
        document_id: str,
        status: str,
        chunks_count: Optional[int] = None,
        error: Optional[str] = None,
    ) -> None:
        """Update document status in MongoDB."""
        try:
            db = self.mongo_client[self._db_name]
            update_doc = {
                "status": status,
                "updated_at": datetime.utcnow().isoformat() + "Z",
            }
            
            if chunks_count is not None:
                update_doc["chunks_count"] = chunks_count
            
            if error:
                update_doc["error_message"] = error
            
            if status == "completed":
                update_doc["processed_at"] = datetime.utcnow().isoformat() + "Z"
            
            db.documents.update_one(
                {"_id": document_id},
                {"$set": update_doc}
            )
            
        except Exception as e:
            logger.error(
                f"Failed to update document status: {e}",
                document_id=document_id,
                status=status,
            )
    
    def _get_config_value(self, key_path: str, default: Any = None) -> Any:
        """Get a config value using dot notation."""
        try:
            keys = key_path.split(".")
            value = self.config
            
            for key in keys:
                if hasattr(value, key):
                    value = getattr(value, key)
                elif isinstance(value, dict) and key in value:
                    value = value[key]
                else:
                    return default
            
            # Call if it's a provider
            if callable(value):
                return value()
            return value
            
        except Exception:
            return default
