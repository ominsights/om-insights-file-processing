# file_processor/config/validator.py
"""
Configuration validation for File Processor.

Extends BaseConfigValidator with FP-specific required keys,
defaults, and numeric ranges.
"""

from typing import Any, Dict

from file_processor.exceptions.configuration import ConfigurationError
from shared_layer.config import BaseConfigValidator
from shared_layer.logging import StructuredLogger

logger=StructuredLogger.get_logger("config-validator")


class ConfigValidator(BaseConfigValidator):
	"""
	File Processor configuration validator.
	
	Inherits dot-notation access, required key checks, defaults,
	and numeric range validation from BaseConfigValidator.
	"""
	
	REQUIRED_KEYS=["s3.documents_bucket", "embedding.provider", "chunking.strategy", "chunking.max_chunk_tokens",
		"mongodb.database", ]
	
	OPTIONAL_DEFAULTS={"s3.region": "ap-south-1", "s3_vectors.enabled": False, "s3_vectors.bucket": "ominsights-vectors",
		"s3_vectors.index_prefix": "indexes", "chunking.overlap_tokens": 50, "limits.max_concurrent_per_user": 5,
		"limits.max_file_size_mb": 50, "limits.storage_limit_mb": 500, "limits.document_limit": 100,
		"llamaparse.result_type": "markdown", "embedding.provider": "openai",
		"embedding.model": "text-embedding-3-small", "embedding.dimensions": 1536, }
	
	# (key_path, min, max, must_be_int)
	NUMERIC_RANGES=[("embedding.dimensions", 1, None, True), ("chunking.max_chunk_tokens", 1, None, True),
		("chunking.overlap_tokens", 0, None, True), ("limits.max_concurrent_per_user", 1, None, True),
		("limits.max_file_size_mb", 1, None, True), ("limits.storage_limit_mb", 1, None, True),
		("limits.document_limit", 1, None, True), ]
	
	@classmethod
	def validate_all(cls, config: Dict[str, Any]) -> Dict[str, Any]:
		"""Run validation, making provider-specific settings conditional."""
		try:
			logger.info("Starting configuration validation...")
			config=cls.apply_defaults(config, logger)
			provider=str(cls._get_nested_value(config, "embedding.provider") or "openai").lower()

			required=list(cls.REQUIRED_KEYS)
			if provider=="bedrock":
				required.extend(["bedrock.model_id", "bedrock.dimensions"])

			missing=[]
			for key_path in required:
				value=cls._get_nested_value(config, key_path)
				if value is None or (isinstance(value, str) and not value.strip()):
					missing.append(key_path)
			if missing:
				raise ValueError(f"Missing required configuration keys: {', '.join(missing)}")

			range_errors=cls.validate_numeric_ranges(config)
			if provider=="bedrock":
				bedrock_dimensions=cls._get_nested_value(config, "bedrock.dimensions")
				if bedrock_dimensions is None:
					pass
				elif not isinstance(bedrock_dimensions, int):
					range_errors.append(f"bedrock.dimensions must be an integer, got {type(bedrock_dimensions).__name__}")
				elif bedrock_dimensions < 1:
					range_errors.append(f"bedrock.dimensions must be >= 1, got {bedrock_dimensions}")
			if range_errors:
				raise ValueError(f"Configuration validation errors: {'; '.join(range_errors)}")

			logger.info("Configuration validation completed successfully")
			return config
		except ValueError as e:
			raise ConfigurationError(str(e)) from e
