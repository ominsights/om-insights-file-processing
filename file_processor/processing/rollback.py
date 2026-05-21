"""Rollback helpers for failed or canceled document processing."""

from typing import Any

from file_processor.models.document import DocumentProcessingContext
from shared_layer.logging import StructuredLogger

logger=StructuredLogger.get_logger("document-processing-rollback")


class ProcessingRollbackService:
	"""Best-effort cleanup for artifacts written before completion."""

	def __init__(self, object_storage: Any, documents_bucket: str, chunk_indexes: list[Any]):
		self.object_storage=object_storage
		self.documents_bucket=documents_bucket
		self.chunk_indexes=chunk_indexes

	def rollback_after_failure(
		self,
		ctx: DocumentProcessingContext,
		*,
		index_name: str,
		chunk_index_write_started: bool,
		reference_write_started: bool,
		reason: str,
	) -> None:
		if chunk_index_write_started:
			self.delete_from_chunk_indexes(ctx, index_name=index_name, reason=reason)
		if reference_write_started:
			self.delete_reference_files(ctx, reason=reason)

	def delete_from_chunk_indexes(
		self,
		ctx: DocumentProcessingContext,
		*,
		index_name: str,
		reason: str = "pipeline_rollback",
	) -> None:
		for store in self.chunk_indexes:
			try:
				deleted=store.delete_vectors(ctx.document_id, index_name)
				logger.info(
					"Rolled back chunk-index writes",
					component="ProcessingRollbackService",
					document_id=ctx.document_id,
					store=store.__class__.__name__,
					deleted_chunks=deleted,
					rollback_reason=reason,
				)
			except Exception as e:
				logger.error(
					"Chunk-index rollback failed",
					component="ProcessingRollbackService",
					document_id=ctx.document_id,
					store=store.__class__.__name__,
					error=str(e),
					rollback_reason=reason,
				)

	def delete_reference_files(
		self,
		ctx: DocumentProcessingContext,
		*,
		reason: str = "pipeline_rollback",
	) -> None:
		prefix=f"processed/{ctx.business_id}/{ctx.document_id}/"
		try:
			version_reader=getattr(self.object_storage, "list_object_versions", None)
			batch_deleter=getattr(self.object_storage, "delete_objects", None)
			if callable(version_reader) and callable(batch_deleter):
				versioned_objects=version_reader(self.documents_bucket, prefix) or []
				if versioned_objects:
					batch_deleter(self.documents_bucket, versioned_objects)
					logger.info(
						"Rolled back versioned reference files",
						component="ProcessingRollbackService",
						document_id=ctx.document_id,
						deleted_objects=len(versioned_objects),
						prefix=prefix,
						rollback_reason=reason,
					)
					return

			objects=self.object_storage.list_objects(self.documents_bucket, prefix) or []
			for obj in objects:
				key=obj.get("Key") if isinstance(obj, dict) else str(obj)
				if key:
					self.object_storage.delete_object(self.documents_bucket, key)
			logger.info(
				"Rolled back reference files",
				component="ProcessingRollbackService",
				document_id=ctx.document_id,
				deleted_objects=len(objects),
				prefix=prefix,
				rollback_reason=reason,
			)
		except AttributeError:
			logger.warning(
				"Storage adapter cannot list/delete reference files for rollback",
				component="ProcessingRollbackService",
				document_id=ctx.document_id,
				prefix=prefix,
				rollback_reason=reason,
			)
		except Exception as e:
			logger.error(
				"Reference rollback failed",
				component="ProcessingRollbackService",
				document_id=ctx.document_id,
				prefix=prefix,
				error=str(e),
				rollback_reason=reason,
			)
