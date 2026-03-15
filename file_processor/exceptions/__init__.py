# file_processor/exceptions/__init__.py
"""
Exception hierarchy for File Processor.

Follows Context Engine pattern with domain-specific exceptions
that inherit from shared OmInsightsException.
"""

from file_processor.exceptions.base import FileProcessorException
from file_processor.exceptions.configuration import ConfigurationError
from file_processor.exceptions.processing import (
    ParsingError,
    ChunkingError,
    EmbeddingError,
    VectorStoreError,
)
from file_processor.exceptions.validation import (
    GateValidationError,
    DuplicateDocumentError,
    StorageLimitExceededError,
    RateLimitExceededError,
    FileNotFoundError,
)

__all__ = [
    # Base
    "FileProcessorException",
    # Configuration
    "ConfigurationError",
    # Processing
    "ParsingError",
    "ChunkingError",
    "EmbeddingError",
    "VectorStoreError",
    # Validation
    "GateValidationError",
    "DuplicateDocumentError",
    "StorageLimitExceededError",
    "RateLimitExceededError",
    "FileNotFoundError",
]
