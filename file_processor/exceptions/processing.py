# file_processor/exceptions/processing.py
"""
Processing-related exceptions for File Processor.

These exceptions are raised during the document processing pipeline:
- Parsing (LlamaParse, BasicText)
- Chunking (header-based, recursive)
- Embedding (Bedrock Titan)
- Vector Storage (MongoDB, S3 Vectors)
"""

from typing import Any, Dict, Optional

from file_processor.exceptions.base import FileProcessorException


class ParsingError(FileProcessorException):
    """Raised when document parsing fails.
    
    Examples:
    - LlamaParse API error
    - Unsupported file format
    - Corrupted file
    - Empty document
    """
    
    def __init__(
        self,
        message: str,
        filename: Optional[str] = None,
        parser: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        cause: Optional[Exception] = None,
        document_id: Optional[str] = None,
    ):
        details = details or {}
        if filename:
            details["filename"] = filename
        if parser:
            details["parser"] = parser
        
        super().__init__(
            message=message,
            details=details,
            stage="parsing",
            component=parser or "DocumentParser",
            cause=cause,
            document_id=document_id,
        )


class ChunkingError(FileProcessorException):
    """Raised when text chunking fails.
    
    Examples:
    - Empty text input
    - Invalid chunk configuration
    - Memory error on large documents
    """
    
    def __init__(
        self,
        message: str,
        strategy: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        cause: Optional[Exception] = None,
        document_id: Optional[str] = None,
    ):
        details = details or {}
        if strategy:
            details["strategy"] = strategy
        
        super().__init__(
            message=message,
            details=details,
            stage="chunking",
            component="DocumentChunker",
            cause=cause,
            document_id=document_id,
        )


class EmbeddingError(FileProcessorException):
    """Raised when embedding generation fails.
    
    Examples:
    - Bedrock API error
    - Throttling
    - Invalid input text
    - Model not available
    """
    
    def __init__(
        self,
        message: str,
        model_id: Optional[str] = None,
        chunk_index: Optional[int] = None,
        details: Optional[Dict[str, Any]] = None,
        cause: Optional[Exception] = None,
        document_id: Optional[str] = None,
    ):
        details = details or {}
        if model_id:
            details["model_id"] = model_id
        if chunk_index is not None:
            details["chunk_index"] = chunk_index
        
        super().__init__(
            message=message,
            details=details,
            stage="embedding",
            component="BedrockEmbeddingAdapter",
            cause=cause,
            document_id=document_id,
        )


class VectorStoreError(FileProcessorException):
    """Raised when vector storage operations fail.
    
    Examples:
    - MongoDB write error
    - S3 Vectors API error
    - Index not found
    - Connection timeout
    """
    
    def __init__(
        self,
        message: str,
        store_type: Optional[str] = None,
        operation: Optional[str] = None,
        index_name: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        cause: Optional[Exception] = None,
        document_id: Optional[str] = None,
    ):
        details = details or {}
        if store_type:
            details["store_type"] = store_type
        if operation:
            details["operation"] = operation
        if index_name:
            details["index_name"] = index_name
        
        super().__init__(
            message=message,
            details=details,
            stage="storage",
            component=store_type or "VectorStore",
            cause=cause,
            document_id=document_id,
        )
