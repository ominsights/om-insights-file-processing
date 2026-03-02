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
"""
from datetime import datetime
from typing import Optional

from file_processor.model.document_models import DocumentProcessingMessage, GateResult
from shared_layer.logging import StructuredLogger

logger=StructuredLogger.get_logger("document-gate")

# Maximum concurrent documents processing per user
MAX_CONCURRENT_PER_USER=5


class DocumentGateService:
	"""Gate/validation layer before document processing."""
	
	def __init__(self, mongo_client, s3_adapter):
		"""
		Args:
			mongo_client: PyMongo client with access to ominsights DB.
			s3_adapter: S3Adapter for verifying file existence.
		"""
		self.mongo_client=mongo_client
		self.db=mongo_client.get_database("ominsights")
		self.documents=self.db["documents"]
		self.s3_adapter=s3_adapter
	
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
			
			# 2. Storage limits check (queries docs collection, like Business Service)
			result=self._check_storage_limits(message)
			if result:
				return result
			
			# 3. File validation — S3 object exists?
			result=self._check_file_exists(message)
			if result:
				return result
			
			# 4. Rate limiting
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
	
	def _check_storage_limits(self, message: DocumentProcessingMessage) -> Optional[GateResult]:
		"""Check storage limits by summing document sizes (same approach as Business Service).

		Business Service's get_storage_usage() sums size_bytes from documents collection.
		We mirror that pattern instead of relying on a usage subdocument.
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
		
		# Free tier: 500 MB, 100 documents
		STORAGE_LIMIT_MB=500
		DOCUMENT_LIMIT=100
		
		if total_mb >= STORAGE_LIMIT_MB:
			logger.warning("Storage limit exceeded", component="DocumentGateService", business_id=message.business_id,
						   used_mb=total_mb, limit_mb=STORAGE_LIMIT_MB)
			return GateResult(action="reject", reason="storage_limit_exceeded", document_id=message.document_id, )
		
		if doc_count >= DOCUMENT_LIMIT:
			logger.warning("Document count limit exceeded", component="DocumentGateService",
						   business_id=message.business_id, count=doc_count, limit=DOCUMENT_LIMIT)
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
		
		if active_count >= MAX_CONCURRENT_PER_USER:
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