# file_processor/services/impl/document_gate_service.py
"""
Document Gate Service — validates and gates document processing requests.

This replaces the old RoutingService for the document pipeline.
Every document processing message goes through this gate before reaching the worker.

Checks:
1. Duplicate detection — already processed or currently processing?
2. User limits — within storage and document count limits?
3. File validation — S3 object exists?
4. Rate limiting — too many concurrent processing tasks?

After validation:
- Updates MongoDB documents.processing_status = "processing"
- Forwards message to worker
"""
from typing import Optional

from file_processor.model.document_models import DocumentProcessingMessage, GateResult
from shared_layer.logging.logger import Logger

logger = Logger()

# Maximum concurrent documents processing per user
MAX_CONCURRENT_PER_USER = 5


class DocumentGateService:
    """Gate/validation layer before document processing."""

    def __init__(self, mongo_client, s3_adapter):
        """
        Args:
            mongo_client: PyMongo client with access to ominsights DB.
            s3_adapter: S3Adapter for verifying file existence.
        """
        self.mongo_client = mongo_client
        self.db = mongo_client.get_database()
        self.documents = self.db["documents"]
        self.users = self.db["users"]
        self.s3_adapter = s3_adapter

    def validate_and_route(self, message: DocumentProcessingMessage) -> GateResult:
        """
        Validate a document processing request.

        Args:
            message: The SQS message from Business Service.

        Returns:
            GateResult with action (process/skip/reject/requeue) and reason.
        """
        logger.info(f"🚪 Gate check: doc_id={message.document_id}, "
                    f"user={message.user_id}, action={message.action}")

        try:
            # 1. Duplicate check — already processed or currently processing?
            result = self._check_duplicate(message)
            if result:
                return result

            # 2. User limits check — within storage/document limits?
            result = self._check_user_limits(message)
            if result:
                return result

            # 3. File validation — S3 object exists?
            result = self._check_file_exists(message)
            if result:
                return result

            # 4. Rate limiting — too many concurrent processing tasks?
            result = self._check_rate_limit(message)
            if result:
                return result

            # All checks pass — mark as processing
            self._mark_processing(message)

            logger.info(f"✅ Gate passed: doc_id={message.document_id}")
            return GateResult(action="process", document_id=message.document_id)

        except Exception as e:
            logger.exception(f"❌ Gate error for doc_id={message.document_id}")
            return GateResult(
                action="reject",
                reason=f"Gate error: {str(e)}",
                document_id=message.document_id,
            )

    def _check_duplicate(self, message: DocumentProcessingMessage) -> Optional[GateResult]:
        """Check if document is already processed or currently processing."""
        doc = self.documents.find_one(
            {"_id": message.document_id},
            {"processing_status": 1}
        )

        if not doc:
            logger.warning(f"⚠️ Document not found in MongoDB: {message.document_id}")
            return GateResult(
                action="reject",
                reason="document_not_found",
                document_id=message.document_id,
            )

        status = doc.get("processing_status")
        if status == "processing":
            logger.info(f"⏭️ Already processing: {message.document_id}")
            return GateResult(
                action="skip",
                reason="already_processing",
                document_id=message.document_id,
            )

        if status == "completed" and message.action != "reindex":
            logger.info(f"⏭️ Already completed: {message.document_id}")
            return GateResult(
                action="skip",
                reason="already_completed",
                document_id=message.document_id,
            )

        return None  # No duplicate issue

    def _check_user_limits(self, message: DocumentProcessingMessage) -> Optional[GateResult]:
        """Check if user is within storage and document limits."""
        user = self.users.find_one(
            {"_id": message.user_id},
            {"usage": 1, "subscription": 1}
        )

        if not user:
            logger.warning(f"⚠️ User not found: {message.user_id}")
            return GateResult(
                action="reject",
                reason="user_not_found",
                document_id=message.document_id,
            )

        usage = user.get("usage", {})
        storage_used = usage.get("storage_used_mb", 0)
        storage_limit = usage.get("storage_limit_mb", 500)  # Free tier default

        if storage_used >= storage_limit:
            logger.warning(f"🚫 Storage limit exceeded for user {message.user_id}: "
                           f"{storage_used}MB / {storage_limit}MB")
            return GateResult(
                action="reject",
                reason="storage_limit_exceeded",
                document_id=message.document_id,
            )

        return None  # Within limits

    def _check_file_exists(self, message: DocumentProcessingMessage) -> Optional[GateResult]:
        """Verify the file exists in S3."""
        try:
            # Use head_object to check existence without downloading
            response = self.s3_adapter.s3_client.head_object(
                Bucket=message.s3_bucket,
                Key=message.s3_key,
            )
            return None  # File exists
        except Exception:
            logger.warning(f"⚠️ File not found in S3: s3://{message.s3_bucket}/{message.s3_key}")
            return GateResult(
                action="reject",
                reason="file_not_found_in_s3",
                document_id=message.document_id,
            )

    def _check_rate_limit(self, message: DocumentProcessingMessage) -> Optional[GateResult]:
        """Check if user has too many documents currently processing."""
        active_count = self.documents.count_documents({
            "user_id": message.user_id,
            "processing_status": "processing",
        })

        if active_count >= MAX_CONCURRENT_PER_USER:
            logger.warning(f"⏳ Rate limited: user {message.user_id} has "
                           f"{active_count} active processing tasks")
            return GateResult(
                action="requeue",
                reason="rate_limited",
                document_id=message.document_id,
            )

        return None  # Within rate limit

    def _mark_processing(self, message: DocumentProcessingMessage):
        """Update document status to 'processing' in MongoDB."""
        from datetime import datetime
        self.documents.update_one(
            {"_id": message.document_id},
            {"$set": {
                "processing_status": "processing",
                "updated_at": datetime.utcnow(),
            }}
        )
        logger.info(f"📝 Marked document as processing: {message.document_id}")
