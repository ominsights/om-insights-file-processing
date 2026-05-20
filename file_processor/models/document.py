# file_processor/models/document.py
"""
Pydantic models for the document RAG processing pipeline.

These models align with:
- Business Service: document_service.py (upload, metadata)
- Business Service: models/tools/document.py (Document, DocumentChunk schemas)
- MCP Server: DocumentSearchHandler (filters by business_id)

Key alignment points:
- S3 key comes from Business Service message (not constructed here)
- MongoDB field is "status" (not "processing_status") — matches Business Service
- business_id is required for MCP Server search filtering
"""
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any

from pydantic import BaseModel, Field


# ─── SQS Message (Business Service → Gate → Worker) ────────────────────────


class DocumentProcessingMessage(BaseModel):
	"""SQS message format for document processing.

	Sent by Business Service after upload_document().
	The s3_key is the storage_key from Business Service.

	Business Service writes: documents/{business_id}/{document_id}.{ext}
	"""
	
	schema_version: str=Field("1.0.0", description="Message schema version for forward-compatible evolution")
	action: str=Field("parse", description="Processing action: parse | reindex | delete")
	document_id: str=Field(..., description="Document ID from MongoDB")
	user_id: str=Field(..., description="Owner user ID")
	business_id: str=Field(..., description="Business ID (used by MCP Server for search isolation)")
	filename: str=Field(..., description="Original filename")
	mime_type: str=Field(..., description="MIME type (application/pdf, etc.)")
	s3_bucket: str=Field(..., description="S3 bucket (from Business Service config)")
	s3_key: str=Field(..., description="S3 object key (from Business Service storage_key)")
	file_size: int=Field(..., gt=0, description="File size in bytes")
	vertical: str=Field("all", description="Vertical identifier supplied by Business Service")
	metadata: Optional[Dict[str, Any]]=Field(None, description="User-provided tags, folder, etc.")
	processing_mode: str=Field("default", description="Processing mode: default | knowledge_base")
	idempotency_key: Optional[str]=Field(None, description="Document-action key for FIFO deduplication on DLQ replay")


# ─── Processing Context (internal to worker) ───────────────────────────────


class DocumentProcessingContext(BaseModel):
	"""Processing context derived from DocumentProcessingMessage.
	Carries all info needed through the parse → chunk → embed → store pipeline."""
	
	document_id: str
	user_id: str
	business_id: str
	filename: str
	mime_type: str
	file_format: str=Field(..., description="File extension (pdf, docx, txt)")
	s3_bucket: str
	s3_key: str
	file_size: int
	vertical: str="all"
	metadata: Optional[Dict[str, Any]]=None
	processing_mode: str="default"


# ─── Document Chunk (matches Business Service DocumentChunk model) ──────────


class DocumentChunk(BaseModel):
	"""A single chunk of a processed document.

	Matches Business Service's models/tools/document.py:DocumentChunk schema.
	MCP Server DocumentSearchHandler filters by business_id.
	"""
	
	chunk_index: int=Field(..., description="Order in document (0-based)")
	content: str=Field(..., description="Actual text content")
	content_length: int=Field(..., description="Character count")
	heading: Optional[str]=Field(None, description="Section heading (if header-based split)")
	page_number: Optional[int]=Field(None, description="Source page number")
	start_char: int=Field(0, description="Start character position in source text")
	end_char: int=Field(0, description="End character position in source text")
	embedding: Optional[List[float]]=Field(None, description="Vector embedding from the configured embedding provider")


# ─── Processing Result ─────────────────────────────────────────────────────


class DocumentProcessingResult(BaseModel):
	"""Result returned after processing a document."""
	
	document_id: str
	user_id: str
	filename: str
	chunks_count: int
	status: str=Field(..., description="completed | failed")
	error_message: Optional[str]=None
	processed_at: str=Field(
		default_factory=lambda: datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
	)


# ─── Gate Result ────────────────────────────────────────────────────────────


class GateResult(BaseModel):
	"""Result of the Gate Lambda validation."""
	
	action: str=Field(..., description="process | skip | reject | requeue")
	reason: Optional[str]=None
	document_id: Optional[str]=None
