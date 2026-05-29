"""Document processing pipeline orchestrator."""

import time
from typing import List, Any, Optional, TYPE_CHECKING

from file_processor.contracts.chunk_index import ChunkIndexProtocol
from file_processor.contracts.chunker import ChunkerProtocol
from file_processor.contracts.document_processor import DocumentProcessorProtocol
from file_processor.contracts.embedder import EmbedderProtocol
from file_processor.contracts.parser import ParserProtocol
from file_processor.exceptions import VectorStoreError
from file_processor.models.document import (DocumentProcessingContext, DocumentChunk, DocumentProcessingResult, )
from file_processor.processing.embedding_context import EmbeddingContextBuilder
from file_processor.processing.embedding_validation import EmbeddingValidator
from file_processor.processing.reference_artifacts import ReferenceArtifactWriter
from file_processor.processing.rollback import ProcessingRollbackService
from file_processor.repositories.document_status import DocumentStatusRepository
from shared_layer.logging import StructuredLogger

if TYPE_CHECKING:
	from file_processor.config.vertical_loader import VerticalConfigLoader

logger=StructuredLogger.get_logger("document-processor")

DOCUMENT_DELETED_DURING_PROCESSING="document_deleted_during_processing"


class DocumentProcessor(DocumentProcessorProtocol):
	"""Processes uploaded documents into embedded chunks for RAG.

	Writes to all configured chunk indexes (dual-write for migration).
	Uses vertical-specific vector index prefix from verticals_config.yaml.
	"""
	
	def __init__(self, parser: ParserProtocol, chunker: ChunkerProtocol, embedder: EmbedderProtocol,
				 object_storage: Any, mongo_client, chunk_indexes: Optional[List[ChunkIndexProtocol]] = None,
				 config: Optional[dict] = None, vertical_loader: "VerticalConfigLoader" = None, ):
		self.parser=parser
		self.chunker=chunker
		self.embedder=embedder
		self.object_storage=object_storage
		self.chunk_indexes=chunk_indexes or []
		self.config=config or {}
		self.vertical_loader=vertical_loader
		
		self.documents_bucket=self._cfg("s3.documents_bucket", "ominsights-documents")
		# Resolve the actual embedding model from the constructed embedder.
		# OpenAI embedder exposes .model; Bedrock adapter exposes .model_id.
		self.embedding_model_id=getattr(self.embedder, 'model', None) or getattr(self.embedder, 'model_id', self._cfg("bedrock.model_id", "unknown"))
		self.embedding_provider=str(self._cfg("embedding.provider", "openai") or "openai").lower()
		self.configured_embedding_dimensions=self._int_cfg("embedding.dimensions", 0)
		self.embedding_context=EmbeddingContextBuilder(config=self.config)
		self.embedding_validator=EmbeddingValidator(model_id=self.embedding_model_id)
		self.reference_artifacts=ReferenceArtifactWriter(
			object_storage=self.object_storage,
			documents_bucket=self.documents_bucket,
		)
		self.rollback=ProcessingRollbackService(
			object_storage=self.object_storage,
			documents_bucket=self.documents_bucket,
			chunk_indexes=self.chunk_indexes,
		)
		self.document_status=DocumentStatusRepository(mongo_client=mongo_client, config=self.config)
	
	def _get_vector_index_prefix(self, vertical: str) -> str:
		"""Get vector index prefix for a vertical.

		Returns the configured prefix from verticals_config.yaml.
		Falls back to 'default' if vertical not found.
		"""
		if self.vertical_loader:
			vertical_config=self.vertical_loader.get_vertical_config(vertical)
			return vertical_config.vectors.index_prefix
		return "default"
	
	# ── Main Pipeline ───────────────────────────────────────────────────────
	
	def process(self, context: DocumentProcessingContext) -> DocumentProcessingResult:
		"""
		Run the full document processing pipeline.

		Args:
			context: All metadata about the document (document_id, s3_key, business_id, etc.)

		Returns:
			DocumentProcessingResult with status, chunks_count, and any errors.
		"""
		doc_id=context.document_id
		started_at=time.perf_counter()
		durations: dict[str, int]={}
		chunk_index_write_started=False
		reference_write_started=False
		logger.info("[Step 0/7] Starting pipeline", component="DocumentProcessor", document_id=doc_id,
					filename=context.filename, business_id=context.business_id, )
		
		try:
			# Step 1: Download raw bytes from object storage
			step_started=time.perf_counter()
			file_bytes=self._download_raw_object(context)
			durations["download_duration_ms"]=self._elapsed_ms(step_started)
			
			# Step 2: Parse → clean text
			step_started=time.perf_counter()
			parsed_text=self._parse_document(file_bytes, context)
			durations["parse_duration_ms"]=self._elapsed_ms(step_started)
			if not parsed_text or not parsed_text.strip():
				return self._fail(context, "Parser returned empty text")
			
			chunks=[]
			if context.processing_mode == "knowledge_base":
				logger.info("[Step 3/7] Skipping chunking/embedding, processing mode is knowledge_base",
							component="DocumentProcessor", document_id=doc_id)
			else:
				# Step 3: Chunk
				step_started=time.perf_counter()
				chunks=self._chunk_text(parsed_text, context)
				durations["chunk_duration_ms"]=self._elapsed_ms(step_started)
				if not chunks:
					return self._fail(context, "Chunker produced no chunks")
				
				# Step 4: Embed
				step_started=time.perf_counter()
				chunks=self._embed_chunks(chunks, context)
				durations["embed_duration_ms"]=self._elapsed_ms(step_started)
				
				# Step 5: Write to all chunk indexes (dual-write). Deletion is a
				# privacy boundary: a late worker must not make a user-deleted
				# document searchable.
				if not self._document_still_exists(context):
					return self._abort_deleted_during_processing(context, started_at, durations)
				step_started=time.perf_counter()
				chunk_index_write_started=bool(chunks and self.chunk_indexes)
				self._write_to_chunk_indexes(chunks, context)
				durations["store_duration_ms"]=self._elapsed_ms(step_started)
				if not self._document_still_exists(context):
					self.rollback.delete_from_chunk_indexes(
						context,
						index_name=self._vector_index_name(context),
						reason=DOCUMENT_DELETED_DURING_PROCESSING,
					)
					return self._abort_deleted_during_processing(context, started_at, durations)
			
			# Step 6: Write reference copy to object storage
			if not self._document_still_exists(context):
				if chunk_index_write_started:
					self.rollback.delete_from_chunk_indexes(
						context,
						index_name=self._vector_index_name(context),
						reason=DOCUMENT_DELETED_DURING_PROCESSING,
					)
				return self._abort_deleted_during_processing(context, started_at, durations)
			step_started=time.perf_counter()
			reference_write_started=True
			self._write_reference_artifacts(parsed_text, chunks, context)
			durations["reference_write_duration_ms"]=self._elapsed_ms(step_started)
			if not self._document_still_exists(context):
				self._rollback_artifacts_after_failure(
					context,
					chunk_index_write_started=chunk_index_write_started,
					reference_write_started=reference_write_started,
					reason=DOCUMENT_DELETED_DURING_PROCESSING,
				)
				return self._abort_deleted_during_processing(context, started_at, durations)

			if chunk_index_write_started:
				self._publish_chunk_indexes(context, expected_count=len(chunks))
				if not self._document_still_exists(context):
					self._rollback_artifacts_after_failure(
						context,
						chunk_index_write_started=chunk_index_write_started,
						reference_write_started=reference_write_started,
						reason=DOCUMENT_DELETED_DURING_PROCESSING,
					)
					return self._abort_deleted_during_processing(context, started_at, durations)
			
			# Step 7: Mark completed. Future callback/event work should emit the
			# completed/failed document state to Business Service after this write.
			# BS Legal then reconciles linked matter source ledgers; FP must not
			# import Legal code or decide brief-source materiality here.
			self.document_status.mark_completed(context, chunks_count=len(chunks))
			
			logger.info("[Step 7/7] Pipeline complete", component="DocumentProcessor", document_id=doc_id,
						chunks_count=len(chunks), **self._duration_log_fields(started_at, durations), )
			
			return DocumentProcessingResult(document_id=doc_id, user_id=context.user_id, filename=context.filename,
											chunks_count=len(chunks), status="completed", )
		
		except Exception as e:
			logger.error("Pipeline failed", component="DocumentProcessor", document_id=doc_id, error=str(e),
						 **self._duration_log_fields(started_at, durations), )
			self._rollback_artifacts_after_failure(
				context,
				chunk_index_write_started=chunk_index_write_started,
				reference_write_started=reference_write_started,
				reason="pipeline_failed_before_completion",
			)
			# Future completion/failure event work must be placed after the
			# following status write, using a BS-owned callback or outbox contract.
			# FP emits document state; BS-owned services decide product consequences.
			self.document_status.mark_failed(context, error=str(e))
			return DocumentProcessingResult(document_id=doc_id, user_id=context.user_id, filename=context.filename,
											chunks_count=0, status="failed", error_message=str(e), )
	
	# ── Pipeline Steps ──────────────────────────────────────────────────────
	
	def _download_raw_object(self, ctx: DocumentProcessingContext) -> bytes:
		"""Step 1: Download the raw file from local disk or S3."""
		file_bytes=self.object_storage.get_object(ctx.s3_bucket, ctx.s3_key)
		logger.info("[Step 1/7] Downloaded raw document", component="DocumentProcessor", document_id=ctx.document_id,
					size_bytes=len(file_bytes), s3_key=ctx.s3_key, )
		return file_bytes
	
	def _parse_document(self, file_bytes: bytes, ctx: DocumentProcessingContext) -> str:
		"""Step 2: Parse raw bytes → clean Markdown text."""
		parsed_text=self.parser.parse(file_bytes, ctx.filename)
		logger.info("[Step 2/7] Parsed document", component="DocumentProcessor", document_id=ctx.document_id,
					chars=len(parsed_text), )
		return parsed_text
	
	def _chunk_text(self, text: str, ctx: DocumentProcessingContext) -> List[DocumentChunk]:
		"""Step 3: Split text into chunks."""
		chunks=self.chunker.chunk(text)
		logger.info("[Step 3/7] Chunked document", component="DocumentProcessor", document_id=ctx.document_id,
					chunks_count=len(chunks), )
		return chunks
	
	def _embed_chunks(self, chunks: List[DocumentChunk], ctx: DocumentProcessingContext) -> List[DocumentChunk]:
		"""Step 4: Generate configured embeddings for each chunk.
		Uses Contextual Embeddings: prepends document metadata (filename, vertical) 
		to the chunk text before embedding to preserve global context in vector space.
		"""
		logger.info(f"[Step 4/7] Embedding {len(chunks)} chunks", component="DocumentProcessor",
					document_id=ctx.document_id, )
		
		embed_texts=self.embedding_context.build_texts(chunks, ctx)
		embeddings=self.embedder.embed_batch(embed_texts)
		self.embedding_validator.validate(embeddings, chunks, ctx)
		
		for chunk, embedding in zip(chunks, embeddings):
			chunk.embedding=embedding
		
		dim=len(embeddings[0]) if embeddings else 0
		logger.info("[Step 4/7] Embedding complete", component="DocumentProcessor", document_id=ctx.document_id,
					dimensions=dim, )
		return chunks
	
	def _write_to_chunk_indexes(self, chunks: List[DocumentChunk], ctx: DocumentProcessingContext):
		"""
		Step 5: Write chunks + embeddings to all chunk indexes (dual-write).

		Current chunk index strategy:
		  - MongoChunkIndexRepository: primary (always writes)
		  - S3VectorsStore: secondary index, skipped when disabled, writes when enabled

		Uses vertical-specific index prefix from verticals_config.yaml.
		Index format: {vertical_prefix}/{business_id}/documents
		"""
		logger.info(f"[Step 5/7] Writing {len(chunks)} chunks to {len(self.chunk_indexes)} chunk index(s)",
					component="DocumentProcessor", document_id=ctx.document_id, )
		
		# Build standardized vector dicts for all stores
		embedding_dimensions=self._embedding_dimensions(chunks)
		context_metadata=self.embedding_context.safe_metadata(ctx)
		vertical=ctx.vertical or "default"
		vectors=[]
		for chunk in chunks:
			vectors.append({"id": f"chunk_{ctx.document_id}_{chunk.chunk_index:04d}", "vector": chunk.embedding,
							"metadata": {"document_id": ctx.document_id, "user_id": ctx.user_id,
										 "business_id": ctx.business_id, "chunk_index": chunk.chunk_index,
										 "content": chunk.content, "content_length": chunk.content_length,
										 "start_char": chunk.start_char, "end_char": chunk.end_char,
										 "page_number": chunk.page_number, "heading": chunk.heading,
										 "embedding_provider": self.embedding_provider,
										 "embedding_model": self.embedding_model_id,
										 "embedding_dimensions": embedding_dimensions,
										 "filename": ctx.filename,
										 "document_type": (ctx.metadata or {}).get("document_type"),
										 "vertical": vertical, **context_metadata, }, })
		
		index_name=self._vector_index_name(ctx)
		
		logger.info("Vector index name", component="DocumentProcessor", document_id=ctx.document_id, vertical=vertical,
					index_name=index_name, )
		
		if not self.chunk_indexes:
			logger.warning("No chunk indexes configured", component="DocumentProcessor", document_id=ctx.document_id)
			return
		
		# Write to all stores. Store index 0 is the authoritative primary
		# retrieval store; secondary stores are migration/dual-write targets.
		for position, store in enumerate(self.chunk_indexes):
			try:
				store.store_vectors(vectors, index_name)
			except Exception as e:
				if position == 0:
					logger.error("Primary chunk index write failed", component="DocumentProcessor",
								 store=store.__class__.__name__, document_id=ctx.document_id, error=str(e), )
					raise
				logger.error("Chunk index write failed", component="DocumentProcessor", store=store.__class__.__name__,
							 document_id=ctx.document_id, error=str(e), )
	
	def _write_reference_artifacts(self, parsed_text: str, chunks: List[DocumentChunk], ctx: DocumentProcessingContext, ):
		"""Step 6: Write extracted text + metadata to object storage for reference."""
		s3_prefix=f"processed/{ctx.business_id}/{ctx.document_id}/"
		self.reference_artifacts.write(
			parsed_text,
			chunks,
			ctx,
			embedding_provider=self.embedding_provider,
			embedding_model_id=self.embedding_model_id,
			embedding_dimensions=self._embedding_dimensions(chunks),
			source_metadata=self.embedding_context.safe_metadata(ctx),
		)
		logger.info("[Step 6/7] Reference files written to object storage", component="DocumentProcessor",
					document_id=ctx.document_id, s3_prefix=s3_prefix, )
	
	def _fail(self, ctx: DocumentProcessingContext, reason: str) -> DocumentProcessingResult:
		"""Helper for non-exception pipeline failures."""
		logger.warning("Pipeline issue", component="DocumentProcessor", document_id=ctx.document_id, reason=reason, )
		# Keep future completion/failure callbacks after the persisted status
		# mutation so BS consumers never react to an event the document record
		# does not yet prove.
		self.document_status.mark_failed(ctx, error=reason)
		return DocumentProcessingResult(document_id=ctx.document_id, user_id=ctx.user_id, filename=ctx.filename,
										chunks_count=0, status="failed", error_message=reason, )

	def _document_still_exists(self, ctx: DocumentProcessingContext) -> bool:
		"""Return whether a late worker is still allowed to write artifacts."""
		return self.document_status.document_exists(ctx)

	def _abort_deleted_during_processing(
		self,
		ctx: DocumentProcessingContext,
		started_at: float,
		durations: dict[str, int],
	) -> DocumentProcessingResult:
		"""Fail closed when a user deletes a document during async processing."""
		logger.warning(
			"Document deleted during processing; aborting artifact writes",
			component="DocumentProcessor",
			document_id=ctx.document_id,
			business_id=ctx.business_id,
			reason=DOCUMENT_DELETED_DURING_PROCESSING,
			**self._duration_log_fields(started_at, durations),
		)
		self.document_status.mark_failed(ctx, error=DOCUMENT_DELETED_DURING_PROCESSING)
		return DocumentProcessingResult(
			document_id=ctx.document_id,
			user_id=ctx.user_id,
			filename=ctx.filename,
			chunks_count=0,
			status="failed",
			error_message=DOCUMENT_DELETED_DURING_PROCESSING,
		)

	def _vector_index_name(self, ctx: DocumentProcessingContext) -> str:
		"""Return logical vector-store index name for this document."""
		vertical=ctx.vertical or "default"
		index_prefix=self._get_vector_index_prefix(vertical)
		return f"{index_prefix}/{ctx.business_id}/documents"

	def _rollback_artifacts_after_failure(
		self,
		ctx: DocumentProcessingContext,
		*,
		chunk_index_write_started: bool,
		reference_write_started: bool,
		reason: str,
	) -> None:
		"""Best-effort rollback for artifacts written before a non-completed exit."""
		self.rollback.rollback_after_failure(
			ctx,
			index_name=self._vector_index_name(ctx),
			chunk_index_write_started=chunk_index_write_started,
			reference_write_started=reference_write_started,
			reason=reason,
		)

	def _publish_chunk_indexes(self, ctx: DocumentProcessingContext, *, expected_count: int) -> None:
		"""Publish staged chunks in stores that support fail-closed publishing."""
		index_name=self._vector_index_name(ctx)
		for position, store in enumerate(self.chunk_indexes):
			publisher=getattr(store, "publish_vectors", None)
			if not callable(publisher):
				continue
			try:
				published=publisher(ctx.document_id, ctx.business_id, index_name)
				logger.info("Published vector writes", component="DocumentProcessor",
							document_id=ctx.document_id, store=store.__class__.__name__,
							published_vectors=published)
				if position == 0 and published != expected_count:
					raise VectorStoreError(
						message=f"Primary vector publish count mismatch: expected {expected_count}, published {published}",
						store_type=store.__class__.__name__,
						operation="publish_vectors",
						index_name=index_name,
						document_id=ctx.document_id,
					)
			except Exception as e:
				if position == 0:
					logger.error("Primary vector publish failed", component="DocumentProcessor",
								 document_id=ctx.document_id, store=store.__class__.__name__, error=str(e))
					raise
				logger.error("Secondary vector publish failed", component="DocumentProcessor",
							 document_id=ctx.document_id, store=store.__class__.__name__, error=str(e))

	def _elapsed_ms(self, started_at: float) -> int:
		return int((time.perf_counter() - started_at) * 1000)

	def _duration_log_fields(self, started_at: float, durations: dict[str, int]) -> dict[str, int]:
		fields={
			"processing_duration_ms": self._elapsed_ms(started_at),
			"parse_duration_ms": durations.get("parse_duration_ms", 0),
			"chunk_duration_ms": durations.get("chunk_duration_ms", 0),
			"embed_duration_ms": durations.get("embed_duration_ms", 0),
			"store_duration_ms": durations.get("store_duration_ms", 0),
		}
		for key, value in durations.items():
			fields.setdefault(key, value)
		return fields
	
	# ── Config Helper ───────────────────────────────────────────────────────
	
	def _cfg(self, dotted_key: str, default=None):
		"""Read a dotted key from config (e.g. 'mongodb.database').
		
		Handles both plain dicts and dependency-injector Configuration objects.
		Configuration objects use attribute access + callable to resolve values.
		"""
		keys=dotted_key.split(".")
		value=self.config
		for key in keys:
			if isinstance(value, dict):
				value=value.get(key)
			elif hasattr(value, key):
				# dependency-injector Configuration: access via attribute
				value=getattr(value, key)
			else:
				return default
			if value is None:
				return default
		# dependency-injector ConfigurationOption is callable — resolve it
		if callable(value) and not isinstance(value, (str, bytes)):
			try:
				resolved=value()
				return resolved if resolved is not None else default
			except Exception:
				return default
		return value

	def _int_cfg(self, dotted_key: str, default: int = 0) -> int:
		"""Read an integer config value without letting malformed env drift crash startup."""
		try:
			return int(self._cfg(dotted_key, default) or default)
		except (TypeError, ValueError):
			return default

	def _embedding_dimensions(self, chunks: List[DocumentChunk]) -> int:
		"""Return actual stored vector dimensions, falling back to configured intent.

		Default-mode docs should report actual vector length. Knowledge-base mode
		has no stored vectors, so the configured dimension is only alignment
		metadata and must not be interpreted as a searchable chunk count.
		"""
		for chunk in chunks:
			if chunk.embedding:
				return len(chunk.embedding)
		return self.configured_embedding_dimensions
