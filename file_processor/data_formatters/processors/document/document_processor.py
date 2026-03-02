# file_processor/data_formatters/processors/document/document_processor.py
"""
Document processor for the RAG pipeline.

Pipeline: Download from S3 → Parse → Chunk → Embed → Store (MongoDB + S3)

Writes to:
  - MongoDB document_chunks: chunks with embeddings (for vector search)
  - S3 processed/{business_id}/{doc_id}/: extracted text (for reference)
  - MongoDB documents: status update to "completed"

CRITICAL alignment with Business Service:
  - MongoDB field is "status" (not "processing_status")
  - S3 key comes from the SQS message (Business Service writes it)
  - business_id is included in chunks (MCP Server filters by it)
"""
import json
from datetime import datetime
from typing import List

from file_processor.data_formatters.processors.document.parser_interface import ParserInterface
from file_processor.data_formatters.processors.document.chunker import DocumentChunker
from file_processor.model.document_models import (
    DocumentProcessingContext,
    DocumentChunk,
    DocumentProcessingResult,
)
from shared_layer.aws.adapters.s3_adapter import S3Adapter
from shared_layer.aws.adapters.bedrock_adapter import BedrockEmbeddingAdapter
from shared_layer.logging import StructuredLogger

logger = StructuredLogger.get_logger("document-processor")


class DocumentProcessor:
    """Processes uploaded documents into embedded chunks for RAG.

    End-to-end pipeline:
    1. Download file from S3 (key from Business Service message)
    2. Parse → clean Markdown (LlamaParse or fallback)
    3. Chunk by headers (with recursive fallback)
    4. Embed with Bedrock Titan v2
    5. Write chunks to MongoDB document_chunks (for vector search)
    6. Write extracted text to S3 processed/ (for reference)
    7. Update MongoDB documents.status
    """

    def __init__(
        self,
        parser: ParserInterface,
        chunker: DocumentChunker,
        bedrock_adapter: BedrockEmbeddingAdapter,
        s3_adapter: S3Adapter,
        mongo_client,
        chunks_bucket: str = "ominsights-documents",
    ):
        self.parser = parser
        self.chunker = chunker
        self.bedrock_adapter = bedrock_adapter
        self.s3_adapter = s3_adapter
        self.mongo_client = mongo_client
        self.db = mongo_client.get_database("ominsights")
        self.document_chunks_collection = self.db["document_chunks"]
        self.documents_collection = self.db["documents"]
        self.chunks_bucket = chunks_bucket

    def process(self, context: DocumentProcessingContext) -> DocumentProcessingResult:
        """Full document processing pipeline."""
        try:
            logger.info("Processing document",
                        component="DocumentProcessor",
                        document_id=context.document_id,
                        filename=context.filename,
                        business_id=context.business_id)

            # Step 1: Download file from S3
            file_bytes = self.s3_adapter.get_object(context.s3_bucket, context.s3_key)
            logger.info("Downloaded from S3",
                        component="DocumentProcessor",
                        size_bytes=len(file_bytes),
                        s3_key=context.s3_key)

            # Step 2: Parse document → clean text/Markdown
            parsed_text = self.parser.parse(file_bytes, context.filename)
            logger.info("Parsed document",
                        component="DocumentProcessor",
                        chars=len(parsed_text))

            if not parsed_text or not parsed_text.strip():
                return self._fail(context, "Parser returned empty text")

            # Step 3: Chunk
            chunks = self.chunker.chunk(parsed_text)
            logger.info("Chunked document",
                        component="DocumentProcessor",
                        chunks_count=len(chunks))

            if not chunks:
                return self._fail(context, "Chunker produced no chunks")

            # Step 4: Embed
            chunks = self._embed_chunks(chunks)

            # Step 5: Write chunks to MongoDB document_chunks
            self._write_chunks_to_mongodb(chunks, context)

            # Step 6: Write extracted text to S3 (reference copy)
            self._write_to_s3(parsed_text, chunks, context)

            # Step 7: Update document status in MongoDB
            self._mark_completed(context, len(chunks))

            result = DocumentProcessingResult(
                document_id=context.document_id,
                user_id=context.user_id,
                filename=context.filename,
                chunks_count=len(chunks),
                status="completed",
            )
            logger.info("Processing completed",
                        component="DocumentProcessor",
                        document_id=context.document_id,
                        chunks_count=result.chunks_count)
            return result

        except Exception as e:
            logger.error("Processing failed",
                         component="DocumentProcessor",
                         document_id=context.document_id,
                         error=str(e))
            self._mark_failed(context, str(e))
            return DocumentProcessingResult(
                document_id=context.document_id,
                user_id=context.user_id,
                filename=context.filename,
                chunks_count=0,
                status="failed",
                error_message=str(e),
            )

    def _embed_chunks(self, chunks: List[DocumentChunk]) -> List[DocumentChunk]:
        """Generate Bedrock Titan v2 embeddings for each chunk."""
        logger.info("Embedding chunks",
                     component="DocumentProcessor",
                     count=len(chunks))
        texts = [chunk.content for chunk in chunks]
        embeddings = self.bedrock_adapter.embed_batch(texts)
        for chunk, embedding in zip(chunks, embeddings):
            chunk.embedding = embedding
        logger.info("Embedding complete",
                     component="DocumentProcessor",
                     dim=len(embeddings[0]) if embeddings else 0)
        return chunks

    def _write_chunks_to_mongodb(self, chunks: List[DocumentChunk],
                                  context: DocumentProcessingContext):
        """Write chunks with embeddings to MongoDB document_chunks collection.

        Schema matches Business Service's DocumentChunk model:
        {
            _id: chunk_{document_id}_{chunk_index},
            document_id, user_id, business_id, chunk_index,
            content, content_length, start_char, end_char,
            page_number, embedding, embedding_model,
            document_filename, document_type, created_at
        }

        business_id is included because MCP Server's
        DocumentSearchHandler filters document_chunks by business_id.
        """
        logger.info("Writing chunks to MongoDB",
                     component="DocumentProcessor",
                     count=len(chunks),
                     document_id=context.document_id)

        # Delete existing chunks for this document (idempotent re-processing)
        self.document_chunks_collection.delete_many({
            "document_id": context.document_id
        })

        chunk_docs = []
        for chunk in chunks:
            chunk_doc = {
                "_id": f"chunk_{context.document_id}_{chunk.chunk_index:03d}",
                "document_id": context.document_id,
                "user_id": context.user_id,
                "business_id": context.business_id,
                "chunk_index": chunk.chunk_index,
                "content": chunk.content,
                "content_length": chunk.content_length,
                "start_char": chunk.start_char,
                "end_char": chunk.end_char,
                "page_number": chunk.page_number,
                "heading": chunk.heading,
                "embedding": chunk.embedding,
                "embedding_model": "amazon.titan-embed-text-v2:0",
                "document_filename": context.filename,
                "document_type": (context.metadata or {}).get("document_type"),
                "created_at": datetime.utcnow(),
            }
            chunk_docs.append(chunk_doc)

        if chunk_docs:
            self.document_chunks_collection.insert_many(chunk_docs)
            logger.info("Chunks written to MongoDB",
                         component="DocumentProcessor",
                         count=len(chunk_docs))

    def _write_to_s3(self, parsed_text: str, chunks: List[DocumentChunk],
                     context: DocumentProcessingContext):
        """Write extracted text and chunk metadata to S3 for reference."""
        s3_prefix = f"processed/{context.business_id}/{context.document_id}/"

        # Save full extracted text
        self.s3_adapter.put_object(
            self.chunks_bucket,
            f"{s3_prefix}extracted.md",
            parsed_text.encode("utf-8"),
        )

        # Save metadata
        metadata = {
            "document_id": context.document_id,
            "user_id": context.user_id,
            "business_id": context.business_id,
            "filename": context.filename,
            "chunks_count": len(chunks),
            "processed_at": datetime.utcnow().isoformat() + "Z",
        }
        self.s3_adapter.put_object(
            self.chunks_bucket,
            f"{s3_prefix}metadata.json",
            json.dumps(metadata).encode("utf-8"),
        )

        logger.info("Reference files written to S3",
                     component="DocumentProcessor",
                     s3_prefix=s3_prefix)

    def _mark_completed(self, context: DocumentProcessingContext, chunks_count: int):
        """Update document status to 'completed' in MongoDB.
        Uses 'status' field to match Business Service schema."""
        self.documents_collection.update_one(
            {"_id": context.document_id},
            {"$set": {
                "status": "completed",
                "chunks_count": chunks_count,
                "processed_at": datetime.utcnow(),
                "updated_at": datetime.utcnow().isoformat(),
                "processing_error": None,
            }}
        )

    def _mark_failed(self, context: DocumentProcessingContext, error: str):
        """Update document status to 'failed' in MongoDB.
        Uses 'status' field to match Business Service schema."""
        self.documents_collection.update_one(
            {"_id": context.document_id},
            {"$set": {
                "status": "failed",
                "processing_error": error,
                "updated_at": datetime.utcnow().isoformat(),
            }}
        )

    def _fail(self, context: DocumentProcessingContext, reason: str) -> DocumentProcessingResult:
        """Helper for non-exception failures."""
        logger.warning("Processing issue",
                       component="DocumentProcessor",
                       document_id=context.document_id,
                       reason=reason)
        self._mark_failed(context, reason)
        return DocumentProcessingResult(
            document_id=context.document_id,
            user_id=context.user_id,
            filename=context.filename,
            chunks_count=0,
            status="failed",
            error_message=reason,
        )
