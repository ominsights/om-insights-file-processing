"""Document status persistence for File Processing."""

from datetime import datetime, timezone
from typing import Any, Optional

from file_processor.models.document import DocumentProcessingContext


def _utc_now() -> datetime:
	return datetime.now(timezone.utc)


def _utc_now_iso() -> str:
	return _utc_now().isoformat().replace("+00:00", "Z")


class DocumentStatusRepository:
	"""Tenant-scoped document status and existence operations."""

	def __init__(self, mongo_client: Any, config: Optional[Any] = None):
		self._config=config
		db_name=self._get_config_value("mongodb.database", "ominsights")
		self.db=mongo_client.get_database(db_name)
		self.documents_collection=self.db["documents"]

	def document_exists(self, ctx: DocumentProcessingContext) -> bool:
		"""Return whether the document still exists for this business."""
		return self.documents_collection.find_one(self._ownership_filter(ctx), {"_id": 1}) is not None

	def mark_completed(self, ctx: DocumentProcessingContext, chunks_count: int) -> None:
		"""Mark a document completed after authoritative artifacts are durable."""
		self.documents_collection.update_one(
			self._ownership_filter(ctx),
			{"$set": {
				"status": "completed",
				"updated_at": _utc_now_iso(),
				"chunks_count": chunks_count,
				"processed_at": _utc_now(),
				"processing_error": None,
			}},
		)

	def mark_failed(self, ctx: DocumentProcessingContext, error: str) -> None:
		"""Record a processing failure without relaxing tenant ownership."""
		self.documents_collection.update_one(
			self._ownership_filter(ctx),
			{"$set": {
				"status": "failed",
				"updated_at": _utc_now_iso(),
				"processing_error": error,
			}},
		)

	def _ownership_filter(self, ctx: DocumentProcessingContext) -> dict[str, Any]:
		return {
			"business_id": ctx.business_id,
			"$or": [{"_id": ctx.document_id}, {"document_id": ctx.document_id}],
		}

	def _get_config_value(self, key_path: str, default: Any = None) -> Any:
		if self._config is None:
			return default
		keys=key_path.split(".")
		value=self._config
		try:
			for key in keys:
				if isinstance(value, dict):
					value=value.get(key)
				elif hasattr(value, key):
					value=getattr(value, key)
				else:
					return default
				if value is None:
					return default
			if callable(value) and not isinstance(value, (str, bytes)):
				return value() or default
			return value
		except Exception:
			return default
