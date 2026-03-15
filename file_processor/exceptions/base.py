# file_processor/exceptions/base.py
"""
Base exception class for File Processor.

Inherits from shared OmInsightsException for consistent error handling
across the platform.
"""

from typing import Any, Dict, Optional

from shared_layer.exceptions import OmInsightsException


class FileProcessorException(OmInsightsException):
    """Base exception for all File Processor errors.
    
    Inherits context capture from OmInsightsException.
    All File Processor exceptions should inherit from this class.
    
    Attributes:
        message: Human-readable error message
        details: Optional dictionary containing additional error context
        stage: Processing stage where error occurred
        component: Component name where error originated
        cause: Original exception that caused this error
        document_id: Document being processed when error occurred
    
    Example:
        raise FileProcessorException(
            message="Failed to process document",
            stage="parsing",
            component="LlamaParseParser",
            details={"filename": "contract.pdf"},
            document_id="doc_xyz789"
        )
    """
    
    def __init__(
        self,
        message: str,
        details: Optional[Dict[str, Any]] = None,
        stage: Optional[str] = None,
        component: Optional[str] = None,
        cause: Optional[Exception] = None,
        document_id: Optional[str] = None,
    ):
        # Add document_id to details if provided
        if document_id:
            details = details or {}
            details["document_id"] = document_id
        
        super().__init__(
            message=message,
            details=details,
            stage=stage,
            component=component,
            cause=cause,
        )
        self.document_id = document_id
