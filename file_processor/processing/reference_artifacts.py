"""Processed reference artifact writer."""

import json
from datetime import datetime, timezone
from typing import Any

from file_processor.models.document import DocumentChunk, DocumentProcessingContext


def _utc_now_iso() -> str:
	return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class ReferenceArtifactWriter:
	"""Write extracted text, metadata, and DR chunk backups."""

	def __init__(self, object_storage: Any, documents_bucket: str):
		self.object_storage=object_storage
		self.documents_bucket=documents_bucket

	def write(
		self,
		parsed_text: str,
		chunks: list[DocumentChunk],
		ctx: DocumentProcessingContext,
		*,
		embedding_provider: str,
		embedding_model_id: str,
		embedding_dimensions: int,
		source_metadata: dict[str, Any],
	) -> None:
		s3_prefix=f"processed/{ctx.business_id}/{ctx.document_id}/"
		self.object_storage.put_object(
			self.documents_bucket,
			f"{s3_prefix}extracted.md",
			parsed_text.encode("utf-8"),
		)
		metadata={
			"document_id": ctx.document_id,
			"user_id": ctx.user_id,
			"business_id": ctx.business_id,
			"filename": ctx.filename,
			"vertical": ctx.vertical,
			"chunks_count": len(chunks),
			"embedding_provider": embedding_provider,
			"embedding_model": embedding_model_id,
			"embedding_dimensions": embedding_dimensions,
			"source_metadata": source_metadata,
			"processed_at": _utc_now_iso(),
		}
		self.object_storage.put_object(
			self.documents_bucket,
			f"{s3_prefix}metadata.json",
			json.dumps(metadata).encode("utf-8"),
		)
		if chunks:
			self.object_storage.put_object(
				self.documents_bucket,
				f"{s3_prefix}chunks.jsonl",
				self._chunks_jsonl(
					chunks,
					ctx,
					embedding_provider=embedding_provider,
					embedding_model_id=embedding_model_id,
					embedding_dimensions=embedding_dimensions,
				).encode("utf-8"),
			)

	def _chunks_jsonl(
		self,
		chunks: list[DocumentChunk],
		ctx: DocumentProcessingContext,
		*,
		embedding_provider: str,
		embedding_model_id: str,
		embedding_dimensions: int,
	) -> str:
		lines=[]
		for chunk in chunks:
			lines.append(json.dumps({
				"chunk_index": chunk.chunk_index,
				"content": chunk.content,
				"heading": chunk.heading,
				"page_number": chunk.page_number,
				"start_char": chunk.start_char,
				"end_char": chunk.end_char,
				"embedding_provider": embedding_provider,
				"embedding_model": embedding_model_id,
				"embedding_dimensions": embedding_dimensions,
				"embedding": chunk.embedding or [],
				"document_id": ctx.document_id,
				"business_id": ctx.business_id,
				"filename": ctx.filename,
				"vertical": ctx.vertical or "default",
			}, separators=(",", ":")))
		return "\n".join(lines) + "\n"
