# file_processor/services/impl/document_gate_service.py
"""
Document Gate Service — validates and gates document processing requests.

Every document processing message goes through this gate before reaching the worker.

Checks:
1. Duplicate detection — already processed or currently processing?
2. User limits — within storage/document count by querying documents collection
3. File validation — S3 object exists?
4. Rate limiting — too many concurrent processing tasks?

After validation:
- Updates MongoDB documents.status = "processing"
- Forwards message to worker

CRITICAL: Uses "status" field (not "processing_status") to match Business Service.

ALL limits come from document_worker_config.yaml — nothing is hardcoded.
"""
from datetime import datetime
from typing import Optional

from file_processor.model.document_models import DocumentProcessingMessage, GateResult
from shared_layer.logging import StructuredLogger

logger=StructuredLogger.get_logger("document-gate")


class DocumentGateService:
	"""Gate/validation layer before document processing."""
	
	def __init__(self, mongo_client, s3_adapter, config=None):
		"""
		Args:
			mongo_client: PyMongo client with access to the configured DB.
			s3_adapter: S3Adapter for verifying file existence.
			config: Configuration dict from document_worker_config.yaml.
		"""
		self.mongo_client=mongo_client
		self.config=config or {}
		
		# Read DB name and limits from config — no hardcoded values
		db_name=self._get_config("mongodb.database", "ominsights")
		self.db=mongo_client.get_database(db_name)
		self.documents=self.db["documents"]
		self.s3_adapter=s3_adapter
		
		# Processing limits from config
		self.max_concurrent_per_user=int(self._get_config("limits.max_concurrent_per_user", 5))
		self.storage_limit_mb=int(self._get_config("limits.storage_limit_mb", 500))
		self.document_limit=int(self._get_config("limits.document_limit", 100))
		self.max_file_size_mb=int(self._get_config("limits.max_file_size_mb", 50))
	
	def _get_config(self, dotted_key: str, default=None):
		"""Read a dotted key from the config dict (e.g. 'mongodb.database')."""
		keys=dotted_key.split(".")
		value=self.config
		for key in keys:
			if isinstance(value, dict):
				value=value.get(key)
			else:
				return default
			if value is None:
				return default
		return value
	
	def validate_and_route(self, message: DocumentProcessingMessage) -> GateResult:
		"""
		Validate a document processing request.

		Args:
			message: The SQS message from Business Service.

		Returns:
			GateResult with action (process/skip/reject/requeue) and reason.
		"""
		logger.info("Gate check starting", component="DocumentGateService", document_id=message.document_id,
					business_id=message.business_id, action=message.action)
		
		try:
			# 1. Duplicate check
			result=self._check_duplicate(message)
			if result:
				return result
			
			# 2. File size check (defense in depth — Business Service also validates)
			result=self._check_file_size(message)
			if result:
				return result
			
			# 3. Storage limits check (queries docs collection, like Business Service)
			result=self._check_storage_limits(message)
			if result:
				return result
			
			# 4. File validation — S3 object exists?
			result=self._check_file_exists(message)
			if result:
				return result
			
			# 5. Rate limiting
			result=self._check_rate_limit(message)
			if result:
				return result
			
			# All checks pass — mark as processing
			self._mark_processing(message)
			
			logger.info("Gate passed", component="DocumentGateService", document_id=message.document_id)
			return GateResult(action="process", document_id=message.document_id)
		
		except Exception as e:
			logger.error("Gate error", component="DocumentGateService", document_id=message.document_id, error=str(e))
			return GateResult(action="reject", reason=f"Gate error: {str(e)}", document_id=message.document_id, )
	
	def _check_duplicate(self, message: DocumentProcessingMessage) -> Optional[GateResult]:
		"""Check if document is already processed or currently processing.
		Uses 'status' field to match Business Service schema."""
		doc=self.documents.find_one({"_id": message.document_id}, {"status": 1})
		
		if not doc:
			logger.warning("Document not found in MongoDB", component="DocumentGateService",
						   document_id=message.document_id)
			return GateResult(action="reject", reason="document_not_found", document_id=message.document_id, )
		
		status=doc.get("status")
		if status=="processing":
			logger.info("Already processing, skipping", component="DocumentGateService",
						document_id=message.document_id)
			return GateResult(action="skip", reason="already_processing", document_id=message.document_id, )
		
		if status=="completed" and message.action!="reindex":
			logger.info("Already completed, skipping", component="DocumentGateService", document_id=message.document_id)
			return GateResult(action="skip", reason="already_completed", document_id=message.document_id, )
		
		return None
	
	def _check_file_size(self, message: DocumentProcessingMessage) -> Optional[GateResult]:
		"""Check if file exceeds max size limit.
		Defense in depth — Business Service also validates, but gate double-checks."""
		file_size_mb=message.file_size / (1024 * 1024)
		if file_size_mb > self.max_file_size_mb:
			logger.warning("File too large", component="DocumentGateService", document_id=message.document_id,
						   file_size_mb=round(file_size_mb, 2), limit_mb=self.max_file_size_mb)
			return GateResult(action="reject", reason="file_too_large", document_id=message.document_id)
		return None
	
	def _check_storage_limits(self, message: DocumentProcessingMessage) -> Optional[GateResult]:
		"""Check storage limits by summing document sizes (same approach as Business Service).

		Business Service's get_storage_usage() sums size_bytes from documents collection.
		We mirror that pattern instead of relying on a usage subdocument.

		Limits come from document_worker_config.yaml.
		"""
		# Sum total storage for this business (matches Business Service pattern)
		pipeline=[{"$match": {"business_id": message.business_id}},
				  {"$group": {"_id": None, "total_bytes": {"$sum": "$size_bytes"}, "count": {"$sum": 1}}}]
		result=list(self.documents.aggregate(pipeline))
		
		if result:
			total_mb=result[0].get("total_bytes", 0) / (1024 * 1024)
			doc_count=result[0].get("count", 0)
		else:
			total_mb=0
			doc_count=0
		
		if total_mb >= self.storage_limit_mb:
			logger.warning("Storage limit exceeded", component="DocumentGateService", business_id=message.business_id,
						   used_mb=total_mb, limit_mb=self.storage_limit_mb)
			return GateResult(action="reject", reason="storage_limit_exceeded", document_id=message.document_id, )
		
		if doc_count >= self.document_limit:
			logger.warning("Document count limit exceeded", component="DocumentGateService",
						   business_id=message.business_id, count=doc_count, limit=self.document_limit)
			return GateResult(action="reject", reason="document_count_exceeded", document_id=message.document_id, )
		
		return None
	
	def _check_file_exists(self, message: DocumentProcessingMessage) -> Optional[GateResult]:
		"""Verify the file exists in S3."""
		try:
			self.s3_adapter.s3_client.head_object(Bucket=message.s3_bucket, Key=message.s3_key, )
			return None
		except Exception:
			logger.warning("File not found in S3", component="DocumentGateService", s3_bucket=message.s3_bucket,
						   s3_key=message.s3_key)
			return GateResult(action="reject", reason="file_not_found_in_s3", document_id=message.document_id, )
	
	def _check_rate_limit(self, message: DocumentProcessingMessage) -> Optional[GateResult]:
		"""Check if business has too many documents currently processing."""
		active_count=self.documents.count_documents({"business_id": message.business_id, "status": "processing", })
		
		if active_count >= self.max_concurrent_per_user:
			logger.warning("Rate limited", component="DocumentGateService", business_id=message.business_id,
						   active_count=active_count)
			return GateResult(action="requeue", reason="rate_limited", document_id=message.document_id, )
		
		return None
	
	def _mark_processing(self, message: DocumentProcessingMessage):
		"""Update document status to 'processing' in MongoDB.
		Uses 'status' field to match Business Service schema."""
		self.documents.update_one({"_id": message.document_id},
								  {"$set": {"status": "processing", "updated_at": datetime.utcnow().isoformat(), }})
		logger.info("Marked as processing", component="DocumentGateService", document_id=message.document_id)