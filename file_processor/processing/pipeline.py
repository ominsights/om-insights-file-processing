# file_processor/processing/pipeline.py
"""
Document Processor — Core RAG Pipeline.

Pipeline: Download → Parse → Chunk → Embed → Store → Update.
Implements DocumentProcessorProtocol from core/interfaces.py.
Uses protocol type hints for all dependencies (dependency inversion).
"""
import json
from datetime import datetime, timezone
from typing import List, Any, Optional, TYPE_CHECKING

from file_processor.core.chunker_protocol import ChunkerProtocol
from file_processor.core.embedder_protocol import EmbedderProtocol
from file_processor.core.parser_protocol import ParserProtocol
from file_processor.core.processor_protocol import DocumentProcessorProtocol
from file_processor.core.vector_store_protocol import VectorStoreProtocol
from file_processor.exceptions import EmbeddingError
from file_processor.models.document import (DocumentProcessingContext, DocumentChunk, DocumentProcessingResult, )
from shared_layer.logging import StructuredLogger

if TYPE_CHECKING:
	from file_processor.config.vertical_loader import VerticalConfigLoader

logger=StructuredLogger.get_logger("document-processor")

_SAFE_CONTEXT_METADATA_KEYS={
	"document_type",
	"matter_id",
	"matter_title",
	"matter_cnr_number",
	"matter_case_number",
	"matter_court_name",
	"project_id",
	"source",
	"source_order_id",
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

		Returns prefix like 'legal' or 'ca' from verticals_config.yaml.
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
		logger.info("[Step 0/7] Starting pipeline", component="DocumentProcessor", document_id=doc_id,
					filename=context.filename, business_id=context.business_id, )
		
		try:
			# Step 1: Download from S3
			file_bytes=self._download_from_s3(context)
			
			# Step 2: Parse → clean text
			parsed_text=self._parse_document(file_bytes, context)
			if not parsed_text or not parsed_text.strip():
				return self._fail(context, "Parser returned empty text")
			
			chunks = []
			if context.processing_mode == "knowledge_base":
				logger.info("[Step 3/7] Skipping chunking/embedding, processing mode is knowledge_base", 
				            component="DocumentProcessor", document_id=doc_id)
			else:
				# Step 3: Chunk
				chunks=self._chunk_text(parsed_text, context)
				if not chunks:
					return self._fail(context, "Chunker produced no chunks")
				
				# Step 4: Embed
				chunks=self._embed_chunks(chunks, context)
				
				# Step 5: Write to all vector stores (dual-write)
				self._write_to_vector_stores(chunks, context)
			
			# Step 6: Write reference copy to S3
			self._write_reference_to_s3(parsed_text, chunks, context)
			
			# Step 7: Mark completed
			self._update_status(context, "completed", chunks_count=len(chunks))
			
			logger.info("[Step 7/7] Pipeline complete", component="DocumentProcessor", document_id=doc_id,
						chunks_count=len(chunks), )
			
			return DocumentProcessingResult(document_id=doc_id, user_id=context.user_id, filename=context.filename,
											chunks_count=len(chunks), status="completed", )
		
		except Exception as e:
			logger.error("Pipeline failed", component="DocumentProcessor", document_id=doc_id, error=str(e), )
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
		Example: legal/biz_123/documents
		"""
		logger.info(f"[Step 5/7] Writing {len(chunks)} chunks to {len(self.vector_stores)} vector store(s)",
					component="DocumentProcessor", document_id=ctx.document_id, )
		
		# Get vertical-specific index prefix. Missing/disabled verticals fall
		# through the loader to neutral defaults.
		vertical=ctx.vertical or "default"
		index_prefix=self._get_vector_index_prefix(vertical)
		
		# Build standardized vector dicts for all stores
		embedding_dimensions=self._embedding_dimensions(chunks)
		context_metadata=self._safe_context_metadata(ctx)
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
		
		# Index name: {vertical_prefix}/{business_id}/documents
		# Example: legal/biz_123/documents
		index_name=f"{index_prefix}/{ctx.business_id}/documents"
		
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
		
		self.documents_collection.update_one({"_id": ctx.document_id}, {"$set": update_fields})
	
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
		for key in _SAFE_CONTEXT_METADATA_KEYS:
			value=metadata.get(key)
			if isinstance(value, (str, int, float, bool)) or value is None:
				safe[key]=value
		return safe
	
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
