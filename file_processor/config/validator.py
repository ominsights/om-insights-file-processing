# file_processor/config/validator.py
"""
Configuration validation for File Processor.

Validates all required configuration at container initialization time.
Follows Context Engine pattern.
"""

from typing import Any, Dict, List, Optional

from file_processor.exceptions.configuration import ConfigurationError
from shared_layer.logging import StructuredLogger

logger = StructuredLogger.get_logger("config-validator")


class ConfigValidator:
    """
    Validates configuration settings for File Processor.
    
    Ensures all required keys are present and values are within
    acceptable ranges before the container initializes services.
    """
    
    # Required configuration keys
    REQUIRED_KEYS = [
        "s3.documents_bucket",
        "bedrock.model_id",
        "bedrock.dimensions",
        "chunking.strategy",
        "chunking.max_chunk_tokens",
        "mongodb.database",
    ]
    
    # Optional keys with defaults
    OPTIONAL_DEFAULTS = {
        "s3.region": "us-east-1",
        "s3_vectors.enabled": False,
        "s3_vectors.bucket": "ominsights-vectors",
        "s3_vectors.index_prefix": "indexes",
        "chunking.overlap_tokens": 50,
        "limits.max_concurrent_per_user": 5,
        "limits.max_file_size_mb": 50,
        "limits.storage_limit_mb": 500,
        "limits.document_limit": 100,
        "llamaparse.result_type": "markdown",
    }
    
    @staticmethod
    def _get_nested_value(config: Dict[str, Any], key_path: str) -> Optional[Any]:
        """Get a value from nested config using dot notation."""
        keys = key_path.split(".")
        value = config
        
        for key in keys:
            if isinstance(value, dict) and key in value:
                value = value[key]
            else:
                return None
        
        return value
    
    @staticmethod
    def _set_nested_value(config: Dict[str, Any], key_path: str, value: Any) -> None:
        """Set a value in nested config using dot notation."""
        keys = key_path.split(".")
        current = config
        
        for key in keys[:-1]:
            if key not in current:
                current[key] = {}
            current = current[key]
        
        current[keys[-1]] = value
    
    @classmethod
    def validate_required_keys(cls, config: Dict[str, Any]) -> None:
        """Validate that all required keys are present."""
        missing_keys = []
        
        for key_path in cls.REQUIRED_KEYS:
            value = cls._get_nested_value(config, key_path)
            if value is None or (isinstance(value, str) and not value.strip()):
                missing_keys.append(key_path)
        
        if missing_keys:
            raise ConfigurationError(
                f"Missing required configuration keys: {', '.join(missing_keys)}",
                details={
                    "missing_keys": missing_keys,
                    "required_keys": cls.REQUIRED_KEYS,
                }
            )
    
    @classmethod
    def apply_defaults(cls, config: Dict[str, Any]) -> Dict[str, Any]:
        """Apply default values for optional keys."""
        for key_path, default_value in cls.OPTIONAL_DEFAULTS.items():
            current_value = cls._get_nested_value(config, key_path)
            if current_value is None:
                cls._set_nested_value(config, key_path, default_value)
                logger.debug(f"Applied default: {key_path}={default_value}")
        
        return config
    
    @classmethod
    def validate_numeric_ranges(cls, config: Dict[str, Any]) -> None:
        """Validate numeric values are within acceptable ranges."""
        # Bedrock dimensions
        dimensions = cls._get_nested_value(config, "bedrock.dimensions")
        if dimensions is not None and (not isinstance(dimensions, int) or dimensions <= 0):
            raise ConfigurationError(
                "Bedrock dimensions must be a positive integer",
                config_key="bedrock.dimensions",
                details={"value": dimensions}
            )
        
        # Chunk tokens
        max_chunk_tokens = cls._get_nested_value(config, "chunking.max_chunk_tokens")
        if max_chunk_tokens is not None and (not isinstance(max_chunk_tokens, int) or max_chunk_tokens <= 0):
            raise ConfigurationError(
                "Max chunk tokens must be a positive integer",
                config_key="chunking.max_chunk_tokens",
                details={"value": max_chunk_tokens}
            )
        
        # Overlap tokens
        overlap_tokens = cls._get_nested_value(config, "chunking.overlap_tokens")
        if overlap_tokens is not None and (not isinstance(overlap_tokens, int) or overlap_tokens < 0):
            raise ConfigurationError(
                "Overlap tokens must be a non-negative integer",
                config_key="chunking.overlap_tokens",
                details={"value": overlap_tokens}
            )
        
        # Limits
        for limit_key in ["max_concurrent_per_user", "max_file_size_mb", "storage_limit_mb", "document_limit"]:
            value = cls._get_nested_value(config, f"limits.{limit_key}")
            if value is not None and (not isinstance(value, int) or value <= 0):
                raise ConfigurationError(
                    f"Limit {limit_key} must be a positive integer",
                    config_key=f"limits.{limit_key}",
                    details={"value": value}
                )
    
    @classmethod
    def validate_all(cls, config: Dict[str, Any]) -> Dict[str, Any]:
        """
        Perform all validation checks.
        
        Args:
            config: Configuration dictionary to validate
            
        Returns:
            Validated config with defaults applied
            
        Raises:
            ConfigurationError: If validation fails
        """
        logger.info("Starting configuration validation...")
        
        # Apply defaults first
        config = cls.apply_defaults(config)
        
        # Validate required keys
        cls.validate_required_keys(config)
        
        # Validate numeric ranges
        cls.validate_numeric_ranges(config)
        
        logger.info("Configuration validation completed successfully")
        
        return config
