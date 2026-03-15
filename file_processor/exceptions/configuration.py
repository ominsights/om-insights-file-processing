# file_processor/exceptions/configuration.py
"""
Configuration-related exceptions for File Processor.

These exceptions are raised during container initialization
and configuration validation.
"""

from typing import Any, Dict, Optional

from file_processor.exceptions.base import FileProcessorException


class ConfigurationError(FileProcessorException):
    """Raised when configuration is invalid or missing.
    
    Examples:
    - Missing required config key
    - Invalid config value type
    - Config file not found
    """
    
    def __init__(
        self,
        message: str,
        config_key: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        cause: Optional[Exception] = None,
    ):
        details = details or {}
        if config_key:
            details["config_key"] = config_key
        
        super().__init__(
            message=message,
            details=details,
            stage="initialization",
            component="ConfigValidator",
            cause=cause,
        )
