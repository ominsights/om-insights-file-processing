# file_processor/ingestion/gate.py
"""
Document Gate — validates and gates document processing requests.

Every document processing message goes through this gate before reaching the worker.

Checks:
1. Duplicate detection — already processed or currently processing?
2. User limits — within storage/document count
3. File validation — S3 object exists?
4. Rate limiting — too many concurrent processing tasks?

Limits are loaded from verticals_config.yaml based on the message's vertical field.
Implements GateProtocol from core/interfaces.py.
"""
from datetime import datetime, timezone
from typing import Optional, TYPE_CHECKING

from file_processor.core.gate_protocol import GateProtocol
from file_processor.models.document import DocumentProcessingMessage, GateResult
from shared_layer.logging import StructuredLogger

if TYPE_CHECKING:
	from file_processor.config.vertical_loader import VerticalConfigLoader

logger=StructuredLogger.get_logger("document-gate")


class DocumentGate(GateProtocol):
	"""
	Validation gate for document processing requests.
	
	Uses vertical-specific limits from verticals_config.yaml.
	Implements GateProtocol from core/interfaces.py.
	"""
	
	def __init__(self, mongo_client, s3_adapter, config: dict = None, vertical_loader: "VerticalConfigLoader" = None, ):
		self.mongo_client=mongo_client
		self.config=config or {}
		self.vertical_loader=vertical_loader
		self.s3_adapter=s3_adapter
		
		# Read DB name from config
		db_name=self._cfg("mongodb.database", "ominsights")
		self.db=mongo_client.get_database(db_name)
		self.documents=self.db["documents"]
		
		# Default limits (fallback if vertical_loader not available)
		self.default_limits={"max_concurrent_per_user": int(self._cfg("default_limits.max_concurrent_per_user", 5)),
							 "storage_limit_mb": int(self._cfg("default_limits.storage_limit_mb", 500)),
							 "document_limit": int(self._cfg("default_limits.document_limit", 100)),
							 "max_file_size_mb": int(self._cfg("default_limits.max_file_size_mb", 50)), }
	
	def validate_and_route(self, message: DocumentProcessingMessage, mark_processing: bool = True) -> GateResult:
		"""
		Validate a document processing request.
		
		Args:
			message: SQS message from Business Service
			mark_processing: Router Lambda uses True. Local gate-check uses
				False so developers can exercise gate rules without mutating
				document status or forwarding to the worker queue.
			
		Returns:
			GateResult with action (process/skip/reject/requeue) and reason
		"""
		vertical=message.vertical or "all"
		limits=self._get_limits(vertical)
		
		logger.info("Gate check starting", component="DocumentGate", document_id=message.document_id,
					business_id=message.business_id, vertical=vertical, )
		
		try:
			# 1. Duplicate check
			if result:=self._check_duplicate(message):
				return result
			
			# 2. File size check
			if result:=self._check_file_size(message, limits):
				return result
			
			# 3. Storage limits check
			if result:=self._check_storage_limits(message, limits):
				return result
			
			# 4. File exists in S3?
			if result:=self._check_file_exists(message):
				return result
			
			# 5. Rate limiting
			if result:=self._check_rate_limit(message, limits):
				return result
			
			# All checks pass. Mutating status is part of the production
			# Router contract, but local confidence checks can run dry.
			if mark_processing:
				self._mark_processing(message)
			logger.info("Gate passed", component="DocumentGate", document_id=message.document_id)
			return GateResult(action="process", document_id=message.document_id)
		
		except Exception as e:
			logger.error("Gate error", component="DocumentGate", document_id=message.document_id, error=str(e))
			return GateResult(action="reject", reason=f"Gate error: {e}", document_id=message.document_id)
	
	def _get_limits(self, vertical: str) -> dict:
		"""Get limits for a vertical from config."""
		if self.vertical_loader:
			limits=self.vertical_loader.get_limits_for_vertical(vertical)
			return {"max_file_size_mb": limits.max_file_size_mb, "storage_limit_mb": limits.storage_limit_mb,
					"document_limit": limits.document_limit,
					"max_concurrent_per_user": limits.max_concurrent_per_user, }
		return self.default_limits
	
	def _check_duplicate(self, message: DocumentProcessingMessage) -> Optional[GateResult]:
		"""Check if document is already processed or processing."""
		doc=self.documents.find_one({"_id": message.document_id}, {"status": 1})
		
		if not doc:
			return GateResult(action="reject", reason="document_not_found", document_id=message.document_id)
		
		status=doc.get("status")
		if status=="processing":
			return GateResult(action="skip", reason="already_processing", document_id=message.document_id)
		
		if status=="completed" and message.action!="reindex":
			return GateResult(action="skip", reason="already_completed", document_id=message.document_id)
		
		return None
	
	def _check_file_size(self, message: DocumentProcessingMessage, limits: dict) -> Optional[GateResult]:
		"""Check if file exceeds max size limit."""
		max_mb=limits["max_file_size_mb"]
		file_mb=message.file_size / (1024 * 1024)
		
		if file_mb > max_mb:
			logger.warning("File too large", document_id=message.document_id, file_mb=round(file_mb, 2),
						   limit_mb=max_mb)
			return GateResult(action="reject", reason="file_too_large", document_id=message.document_id)
		return None
	
	def _check_storage_limits(self, message: DocumentProcessingMessage, limits: dict) -> Optional[GateResult]:
		"""Check storage and document count limits."""
		pipeline=[{"$match": {"business_id": message.business_id}},
				  {"$group": {"_id": None, "total_bytes": {"$sum": "$size_bytes"}, "count": {"$sum": 1}}}, ]
		result=list(self.documents.aggregate(pipeline))
		
		total_mb=result[0].get("total_bytes", 0) / (1024 * 1024) if result else 0
		doc_count=result[0].get("count", 0) if result else 0
		
		if total_mb >= limits["storage_limit_mb"]:
			return GateResult(action="reject", reason="storage_limit_exceeded", document_id=message.document_id)
		
		if doc_count >= limits["document_limit"]:
			return GateResult(action="reject", reason="document_count_exceeded", document_id=message.document_id)
		
		return None
	
	def _check_file_exists(self, message: DocumentProcessingMessage) -> Optional[GateResult]:
		"""Verify file exists in S3."""
		try:
			self.s3_adapter.s3_client.head_object(Bucket=message.s3_bucket, Key=message.s3_key)
			return None
		except Exception:
			return GateResult(action="reject", reason="file_not_found_in_s3", document_id=message.document_id)
	
	def _check_rate_limit(self, message: DocumentProcessingMessage, limits: dict) -> Optional[GateResult]:
		"""Check concurrent processing limit."""
		active=self.documents.count_documents({"business_id": message.business_id, "status": "processing"})
		
		if active >= limits["max_concurrent_per_user"]:
			return GateResult(action="requeue", reason="rate_limited", document_id=message.document_id)
		return None
	
	def _mark_processing(self, message: DocumentProcessingMessage):
		"""Update document status to processing."""
		updated_at=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
		self.documents.update_one({"_id": message.document_id},
								  {"$set": {"status": "processing", "updated_at": updated_at}}, )
	
	def _cfg(self, key: str, default=None):
		"""Read dotted config key."""
		keys=key.split(".")
		value=self.config
		for k in keys:
			if isinstance(value, dict):
				value=value.get(k)
			elif hasattr(value, k):
				value=getattr(value, k)
			else:
				return default
			if value is None:
				return default
		if callable(value) and not isinstance(value, (str, bytes)):
			try:
				resolved=value()
				return resolved if resolved is not None else default
			except Exception:
				return default
		return value
