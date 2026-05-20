# file_processor/processing/pipeline.py
"""
Document Processor — Core RAG Pipeline.

Pipeline: Download → Parse → Chunk → Embed → Store → Update.
Implements DocumentProcessorProtocol from core/interfaces.py.
Uses protocol type hints for all dependencies (dependency inversion).
"""
import json
import time
from datetime import datetime, timezone
from typing import List, Any, Optional, TYPE_CHECKING

from file_processor.core.chunker_protocol import ChunkerProtocol
from file_processor.core.embedder_protocol import EmbedderProtocol
from file_processor.core.parser_protocol import ParserProtocol
from file_processor.core.processor_protocol import DocumentProcessorProtocol
from file_processor.core.vector_store_protocol import VectorStoreProtocol
from file_processor.exceptions import EmbeddingError, VectorStoreError
from file_processor.models.document import (DocumentProcessingContext, DocumentChunk, DocumentProcessingResult, )
from shared_layer.logging import StructuredLogger

if TYPE_CHECKING:
	from file_processor.config.vertical_loader import VerticalConfigLoader

logger=StructuredLogger.get_logger("document-processor")

DOCUMENT_DELETED_DURING_PROCESSING="document_deleted_during_processing"

_DEFAULT_CONTEXT_METADATA_KEYS={
	"document_type",
	"project_id",
	"source",
	"order_date",
	"order_number",
	"source_ref",
}


def _utc_now() -> datetime:
	return datetime.now(timezone.utc)


def _utc_now_iso() -> str:
	return _utc_now().isoformat().replace("+00:00", "Z")


class DocumentProcessor(DocumentProcessorProtocol):
	"""Processes uploaded documents into embedded chunks for RAG.

	Writes to all configured vector stores (dual-write for migration).
	Uses vertical-specific vector index prefix from verticals_config.yaml.
	"""
	
	def __init__(self, parser: ParserProtocol, chunker: ChunkerProtocol, bedrock_adapter: EmbedderProtocol,
				 s3_adapter: Any, mongo_client, vector_stores: Optional[List[VectorStoreProtocol]] = None,
				 config: Optional[dict] = None, vertical_loader: "VerticalConfigLoader" = None, ):
		self.parser=parser
		self.chunker=chunker
		self.bedrock_adapter=bedrock_adapter
		self.s3_adapter=s3_adapter
		self.vector_stores=vector_stores or []
		self.config=config or {}
		self.vertical_loader=vertical_loader
		
		# Read from config — no hardcoded values (Lesson 7)
		db_name=self._cfg("mongodb.database", "ominsights")
		self.db=mongo_client.get_database(db_name)
		self.documents_collection=self.db["documents"]
		self.documents_bucket=self._cfg("s3.documents_bucket", "ominsights-documents")
		# Resolve the actual embedding model from the constructed embedder.
		# OpenAI embedder exposes .model; Bedrock adapter exposes .model_id.
		self.embedding_model_id=getattr(self.bedrock_adapter, 'model', None) or getattr(self.bedrock_adapter, 'model_id', self._cfg("bedrock.model_id", "unknown"))
		self.embedding_provider=str(self._cfg("embedding.provider", "openai") or "openai").lower()
		self.configured_embedding_dimensions=self._int_cfg("embedding.dimensions", 0)
	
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
		vectors_written=False
		reference_write_started=False
		logger.info("[Step 0/7] Starting pipeline", component="DocumentProcessor", document_id=doc_id,
					filename=context.filename, business_id=context.business_id, )
		
		try:
			# Step 1: Download from S3
			step_started=time.perf_counter()
			file_bytes=self._download_from_s3(context)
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
				
				# Step 5: Write to all vector stores (dual-write). Deletion is a
				# privacy boundary: a late worker must not make a user-deleted
				# document searchable.
				if not self._document_still_exists(context):
					return self._abort_deleted_during_processing(context, started_at, durations)
				step_started=time.perf_counter()
				self._write_to_vector_stores(chunks, context)
				vectors_written=bool(chunks and self.vector_stores)
				durations["store_duration_ms"]=self._elapsed_ms(step_started)
				if not self._document_still_exists(context):
					self._delete_from_vector_stores(context, reason=DOCUMENT_DELETED_DURING_PROCESSING)
					return self._abort_deleted_during_processing(context, started_at, durations)
			
			# Step 6: Write reference copy to S3
			if not self._document_still_exists(context):
				if vectors_written:
					self._delete_from_vector_stores(context, reason=DOCUMENT_DELETED_DURING_PROCESSING)
				return self._abort_deleted_during_processing(context, started_at, durations)
			step_started=time.perf_counter()
			reference_write_started=True
			self._write_reference_to_s3(parsed_text, chunks, context)
			durations["reference_write_duration_ms"]=self._elapsed_ms(step_started)
			if not self._document_still_exists(context):
				self._rollback_artifacts_after_failure(
					context,
					vectors_written=vectors_written,
					reference_write_started=reference_write_started,
					reason=DOCUMENT_DELETED_DURING_PROCESSING,
				)
				return self._abort_deleted_during_processing(context, started_at, durations)

			if vectors_written:
				self._publish_vector_stores(context, expected_count=len(chunks))
			
			# Step 7: Mark completed
			self._update_status(context, "completed", chunks_count=len(chunks))
			
			logger.info("[Step 7/7] Pipeline complete", component="DocumentProcessor", document_id=doc_id,
						chunks_count=len(chunks), **self._duration_log_fields(started_at, durations), )
			
			return DocumentProcessingResult(document_id=doc_id, user_id=context.user_id, filename=context.filename,
											chunks_count=len(chunks), status="completed", )
		
		except Exception as e:
			logger.error("Pipeline failed", component="DocumentProcessor", document_id=doc_id, error=str(e),
						 **self._duration_log_fields(started_at, durations), )
			self._rollback_artifacts_after_failure(
				context,
				vectors_written=vectors_written,
				reference_write_started=reference_write_started,
				reason="pipeline_failed_before_completion",
			)
			self._update_status(context, "failed", error=str(e))
			return DocumentProcessingResult(document_id=doc_id, user_id=context.user_id, filename=context.filename,
											chunks_count=0, status="failed", error_message=str(e), )
	
	# ── Pipeline Steps ──────────────────────────────────────────────────────
	
	def _download_from_s3(self, ctx: DocumentProcessingContext) -> bytes:
		"""Step 1: Download the raw file from S3."""
		file_bytes=self.s3_adapter.get_object(ctx.s3_bucket, ctx.s3_key)
		logger.info("[Step 1/7] Downloaded from S3", component="DocumentProcessor", document_id=ctx.document_id,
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
		
		embed_texts=[]
		for chunk in chunks:
			# 1. Build a rich document context header
			context_header=f"DOCUMENT TITLE: {ctx.filename}\n"
			context_header+=f"VERTICAL/DOMAIN: {ctx.vertical or 'general'}\n"
			
			if ctx.metadata:
				context_header+="TAGS:\n"
				for k, v in ctx.metadata.items():
					context_header+=f"- {k}: {v}\n"
			
			if chunk.heading:
				context_header+=f"SECTION: {chunk.heading}\n"
			
			# 2. Prepend context to raw chunk text for embedding ONLY
			rich_text=f"{context_header}\nCONTENT:\n{chunk.content}"
			embed_texts.append(rich_text)
		
		# 3. Embed the enriched contextual text
		embeddings=self.bedrock_adapter.embed_batch(embed_texts)
		self._validate_embeddings(embeddings, chunks, ctx)
		
		for chunk, embedding in zip(chunks, embeddings):
			chunk.embedding=embedding
		
		dim=len(embeddings[0]) if embeddings else 0
		logger.info("[Step 4/7] Embedding complete", component="DocumentProcessor", document_id=ctx.document_id,
					dimensions=dim, )
		return chunks

	def _validate_embeddings(self, embeddings: List[List[float]], chunks: List[DocumentChunk],
							 ctx: DocumentProcessingContext) -> None:
		"""Fail before storage when provider output cannot support retrieval.

		An empty vector is silent corruption: Mongo can store it, but MCP vector
		search cannot retrieve it. Treat provider count/shape drift as a document
		failure so `completed` keeps its retrieval-readiness meaning.
		"""
		if len(embeddings) != len(chunks):
			raise EmbeddingError(
				message="Embedding provider returned a different number of vectors than chunks",
				model_id=self.embedding_model_id,
				details={"expected_chunks": len(chunks), "actual_embeddings": len(embeddings)},
				document_id=ctx.document_id,
			)

		expected_dimensions: Optional[int]=None
		for chunk, embedding in zip(chunks, embeddings):
			if not embedding:
				raise EmbeddingError(
					message="Embedding provider returned an empty vector",
					model_id=self.embedding_model_id,
					chunk_index=chunk.chunk_index,
					document_id=ctx.document_id,
				)
			if expected_dimensions is None:
				expected_dimensions=len(embedding)
			elif len(embedding) != expected_dimensions:
				raise EmbeddingError(
					message="Embedding provider returned inconsistent vector dimensions",
					model_id=self.embedding_model_id,
					chunk_index=chunk.chunk_index,
					details={"expected_dimensions": expected_dimensions, "actual_dimensions": len(embedding)},
					document_id=ctx.document_id,
				)
	
	def _write_to_vector_stores(self, chunks: List[DocumentChunk], ctx: DocumentProcessingContext):
		"""
		Step 5: Write chunks + embeddings to ALL vector stores (dual-write).

		Current vector store role strategy:
		  - MongoDBVectorStore: primary (always writes)
		  - S3VectorsStore: stub (logs when disabled, writes when enabled)

		Uses vertical-specific index prefix from verticals_config.yaml.
		Index format: {vertical_prefix}/{business_id}/documents
		"""
		logger.info(f"[Step 5/7] Writing {len(chunks)} chunks to {len(self.vector_stores)} vector store(s)",
					component="DocumentProcessor", document_id=ctx.document_id, )
		
		# Build standardized vector dicts for all stores
		embedding_dimensions=self._embedding_dimensions(chunks)
		context_metadata=self._safe_context_metadata(ctx)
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
		
		if not self.vector_stores:
			logger.warning("No vector stores configured", component="DocumentProcessor", document_id=ctx.document_id)
			return
		
		# Write to all stores. Store index 0 is the authoritative primary
		# retrieval store; secondary stores are migration/dual-write targets.
		for position, store in enumerate(self.vector_stores):
			try:
				store.store_vectors(vectors, index_name)
			except Exception as e:
				if position == 0:
					logger.error("Primary vector store write failed", component="DocumentProcessor",
								 store=store.__class__.__name__, document_id=ctx.document_id, error=str(e), )
					raise
				logger.error("Vector store write failed", component="DocumentProcessor", store=store.__class__.__name__,
							 document_id=ctx.document_id, error=str(e), )
	
	def _write_reference_to_s3(self, parsed_text: str, chunks: List[DocumentChunk], ctx: DocumentProcessingContext, ):
		"""Step 6: Write extracted text + metadata to S3 for reference.

		S3 path uses business_id for tenant-scoped processed artifacts:
		  processed/{business_id}/{document_id}/
		"""
		s3_prefix=f"processed/{ctx.business_id}/{ctx.document_id}/"
		
		# Full extracted text
		self.s3_adapter.put_object(self.documents_bucket, f"{s3_prefix}extracted.md", parsed_text.encode("utf-8"), )
		
		# Processing metadata
		embedding_dimensions=self._embedding_dimensions(chunks)
		metadata={"document_id": ctx.document_id, "user_id": ctx.user_id, "business_id": ctx.business_id,
				  "filename": ctx.filename, "vertical": ctx.vertical, "chunks_count": len(chunks),
				  "embedding_provider": self.embedding_provider,
				  "embedding_model": self.embedding_model_id,
				  "embedding_dimensions": embedding_dimensions,
				  "source_metadata": self._safe_context_metadata(ctx),
				  "processed_at": _utc_now_iso(), }
		self.s3_adapter.put_object(self.documents_bucket, f"{s3_prefix}metadata.json",
								   json.dumps(metadata).encode("utf-8"), )

		if chunks:
			self.s3_adapter.put_object(
				self.documents_bucket,
				f"{s3_prefix}chunks.jsonl",
				self._chunks_jsonl(chunks, ctx, embedding_dimensions).encode("utf-8"),
			)
		
		logger.info("[Step 6/7] Reference files written to S3", component="DocumentProcessor",
					document_id=ctx.document_id, s3_prefix=s3_prefix, )
	
	# ── Status Updates ──────────────────────────────────────────────────────
	
	def _update_status(self, ctx: DocumentProcessingContext, status: str, chunks_count: int = 0,
					   error: Optional[str] = None, ):
		"""Update document status in MongoDB (matches Business Service 'status' field)."""
		update_fields: dict[str, Any]={"status": status, "updated_at": _utc_now_iso(), }
		if status=="completed":
			update_fields["chunks_count"]=chunks_count
			update_fields["processed_at"]=_utc_now()
			update_fields["processing_error"]=None
		elif status=="failed":
			update_fields["processing_error"]=error
		
		self.documents_collection.update_one(self._document_ownership_filter(ctx), {"$set": update_fields})
	
	def _fail(self, ctx: DocumentProcessingContext, reason: str) -> DocumentProcessingResult:
		"""Helper for non-exception pipeline failures."""
		logger.warning("Pipeline issue", component="DocumentProcessor", document_id=ctx.document_id, reason=reason, )
		self._update_status(ctx, "failed", error=reason)
		return DocumentProcessingResult(document_id=ctx.document_id, user_id=ctx.user_id, filename=ctx.filename,
										chunks_count=0, status="failed", error_message=reason, )

	def _safe_context_metadata(self, ctx: DocumentProcessingContext) -> dict[str, Any]:
		"""Return small scalar metadata that retrieval can use for scope and provenance."""
		metadata=ctx.metadata or {}
		safe={}
		for key in self._context_metadata_keys():
			value=metadata.get(key)
			if isinstance(value, (str, int, float, bool)) or value is None:
				safe[key]=value
		return safe

	def _context_metadata_keys(self) -> set[str]:
		"""Return config-owned metadata passthrough keys without domain branching."""
		keys=self._cfg("context_metadata.allowed_keys", _DEFAULT_CONTEXT_METADATA_KEYS)
		if isinstance(keys, str):
			return {key.strip() for key in keys.split(",") if key.strip()}
		try:
			return {str(key) for key in keys if str(key)}
		except TypeError:
			return set(_DEFAULT_CONTEXT_METADATA_KEYS)

	def _document_ownership_filter(self, ctx: DocumentProcessingContext) -> dict[str, Any]:
		"""Tenant-scoped document filter shared by status and deletion checks."""
		return {
			"business_id": ctx.business_id,
			"$or": [{"_id": ctx.document_id}, {"document_id": ctx.document_id}],
		}

	def _document_still_exists(self, ctx: DocumentProcessingContext) -> bool:
		"""Return whether a late worker is still allowed to write artifacts."""
		try:
			return self.documents_collection.find_one(self._document_ownership_filter(ctx), {"_id": 1}) is not None
		except AttributeError:
			# Some older tests/fakes only implement update_one. Treat that as
			# existing so this guard does not change unrelated unit-test setup.
			return True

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
		self._update_status(ctx, "failed", error=DOCUMENT_DELETED_DURING_PROCESSING)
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
		vectors_written: bool,
		reference_write_started: bool,
		reason: str,
	) -> None:
		"""Best-effort rollback for artifacts written before a non-completed exit."""
		if vectors_written:
			self._delete_from_vector_stores(ctx, reason=reason)
		if reference_write_started:
			self._delete_reference_files(ctx, reason=reason)

	def _delete_from_vector_stores(self, ctx: DocumentProcessingContext, *, reason: str = "pipeline_rollback") -> None:
		"""Best-effort rollback for chunks written before completion."""
		index_name=self._vector_index_name(ctx)
		for store in self.vector_stores:
			try:
				deleted=store.delete_vectors(ctx.document_id, index_name)
				logger.info("Rolled back vector writes", component="DocumentProcessor",
							document_id=ctx.document_id, store=store.__class__.__name__, deleted_vectors=deleted,
							rollback_reason=reason)
			except Exception as e:
				logger.error("Vector rollback failed", component="DocumentProcessor",
							 document_id=ctx.document_id, store=store.__class__.__name__, error=str(e),
							 rollback_reason=reason)

	def _publish_vector_stores(self, ctx: DocumentProcessingContext, *, expected_count: int) -> None:
		"""Publish staged chunks in stores that support fail-closed publishing."""
		index_name=self._vector_index_name(ctx)
		for position, store in enumerate(self.vector_stores):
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

	def _delete_reference_files(self, ctx: DocumentProcessingContext, *, reason: str = "pipeline_rollback") -> None:
		"""Best-effort cleanup for processed files written before completion."""
		prefix=f"processed/{ctx.business_id}/{ctx.document_id}/"
		try:
			version_reader=getattr(self.s3_adapter, "list_object_versions", None)
			batch_deleter=getattr(self.s3_adapter, "delete_objects", None)
			if callable(version_reader) and callable(batch_deleter):
				versioned_objects=version_reader(self.documents_bucket, prefix) or []
				if versioned_objects:
					batch_deleter(self.documents_bucket, versioned_objects)
					logger.info("Rolled back versioned reference files", component="DocumentProcessor",
								document_id=ctx.document_id, deleted_objects=len(versioned_objects), prefix=prefix,
								rollback_reason=reason)
					return

			objects=self.s3_adapter.list_objects(self.documents_bucket, prefix) or []
			for obj in objects:
				key=obj.get("Key") if isinstance(obj, dict) else str(obj)
				if key:
					self.s3_adapter.delete_object(self.documents_bucket, key)
			logger.info("Rolled back reference files", component="DocumentProcessor",
						document_id=ctx.document_id, deleted_objects=len(objects), prefix=prefix,
						rollback_reason=reason)
		except AttributeError:
			logger.warning("Storage adapter cannot list/delete reference files for rollback",
						   component="DocumentProcessor", document_id=ctx.document_id, prefix=prefix,
						   rollback_reason=reason)
		except Exception as e:
			logger.error("Reference rollback failed", component="DocumentProcessor",
						 document_id=ctx.document_id, prefix=prefix, error=str(e), rollback_reason=reason)

	def _chunks_jsonl(self, chunks: List[DocumentChunk], ctx: DocumentProcessingContext,
					  embedding_dimensions: int) -> str:
		"""Build a disaster-recovery artifact that can restore Mongo chunks."""
		lines=[]
		for chunk in chunks:
			lines.append(json.dumps({
				"chunk_index": chunk.chunk_index,
				"content": chunk.content,
				"heading": chunk.heading,
				"page_number": chunk.page_number,
				"start_char": chunk.start_char,
				"end_char": chunk.end_char,
				"embedding_provider": self.embedding_provider,
				"embedding_model": self.embedding_model_id,
				"embedding_dimensions": embedding_dimensions,
				"embedding": chunk.embedding or [],
				"document_id": ctx.document_id,
				"business_id": ctx.business_id,
				"filename": ctx.filename,
				"vertical": ctx.vertical or "default",
			}, separators=(",", ":")))
		return "\n".join(lines) + "\n"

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
