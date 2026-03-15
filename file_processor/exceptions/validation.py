# file_processor/exceptions/validation.py
"""
Validation-related exceptions for File Processor.

These exceptions are raised during the gate phase:
- Duplicate detection
- Storage/document limits
- File existence checks
- Rate limiting
"""

from typing import Any, Dict, Optional

from file_processor.exceptions.base import FileProcessorException


class GateValidationError(FileProcessorException):
    """Base class for gate validation errors.
    
    Raised when a document fails gate validation checks.
    """
    
    def __init__(
        self,
        message: str,
        action: str = "reject",
        details: Optional[Dict[str, Any]] = None,
        cause: Optional[Exception] = None,
        document_id: Optional[str] = None,
    ):
        details = details or {}
        details["action"] = action
        
        super().__init__(
            message=message,
            details=details,
            stage="gate",
            component="GateService",
            cause=cause,
            document_id=document_id,
        )
        self.action = action


class DuplicateDocumentError(GateValidationError):
    """Raised when a document is already being processed or completed.
    
    Examples:
    - Document already in processing queue
    - Document already processed successfully
    - Duplicate upload within short time window
    """
    
    def __init__(
        self,
        message: str,
        document_id: Optional[str] = None,
        existing_status: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        cause: Optional[Exception] = None,
    ):
        details = details or {}
        if existing_status:
            details["existing_status"] = existing_status
        
        super().__init__(
            message=message,
            action="skip",
            details=details,
            cause=cause,
            document_id=document_id,
        )


class StorageLimitExceededError(GateValidationError):
    """Raised when user exceeds storage quota.
    
    Examples:
    - Total storage exceeds plan limit
    - Document count exceeds plan limit
    - Single file exceeds max size
    """
    
    def __init__(
        self,
        message: str,
        limit_type: str,
        current_value: Optional[float] = None,
        limit_value: Optional[float] = None,
        details: Optional[Dict[str, Any]] = None,
        cause: Optional[Exception] = None,
        document_id: Optional[str] = None,
    ):
        details = details or {}
        details["limit_type"] = limit_type
        if current_value is not None:
            details["current_value"] = current_value
        if limit_value is not None:
            details["limit_value"] = limit_value
        
        super().__init__(
            message=message,
            action="reject",
            details=details,
            cause=cause,
            document_id=document_id,
        )


class RateLimitExceededError(GateValidationError):
    """Raised when user exceeds concurrent processing limit.
    
    Examples:
    - Too many documents processing simultaneously
    - API rate limit exceeded
    """
    
    def __init__(
        self,
        message: str,
        current_count: Optional[int] = None,
        max_count: Optional[int] = None,
        retry_after_seconds: Optional[int] = None,
        details: Optional[Dict[str, Any]] = None,
        cause: Optional[Exception] = None,
        document_id: Optional[str] = None,
    ):
        details = details or {}
        if current_count is not None:
            details["current_count"] = current_count
        if max_count is not None:
            details["max_count"] = max_count
        if retry_after_seconds is not None:
            details["retry_after_seconds"] = retry_after_seconds
        
        super().__init__(
            message=message,
            action="requeue",
            details=details,
            cause=cause,
            document_id=document_id,
        )


class FileNotFoundError(GateValidationError):
    """Raised when source file doesn't exist in S3.
    
    Examples:
    - File deleted before processing started
    - Invalid S3 key
    - Bucket access denied
    """
    
    def __init__(
        self,
        message: str,
        bucket: Optional[str] = None,
        key: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        cause: Optional[Exception] = None,
        document_id: Optional[str] = None,
    ):
        details = details or {}
        if bucket:
            details["bucket"] = bucket
        if key:
            details["key"] = key
        
        super().__init__(
            message=message,
            action="reject",
            details=details,
            cause=cause,
            document_id=document_id,
        )
