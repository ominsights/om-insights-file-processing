# file_processor/config/validator.py
"""
Configuration validation for File Processor.

Extends BaseConfigValidator with FP-specific required keys,
defaults, and numeric ranges.
"""

from typing import Any, Dict

from shared_layer.config import BaseConfigValidator
from shared_layer.logging import StructuredLogger

from file_processor.exceptions.configuration import ConfigurationError

logger = StructuredLogger.get_logger("config-validator")


class ConfigValidator(BaseConfigValidator):
	"""
	File Processor configuration validator.
	
	Inherits dot-notation access, required key checks, defaults,
	and numeric range validation from BaseConfigValidator.
	"""
	
	REQUIRED_KEYS = [
		"s3.documents_bucket",
		"bedrock.model_id",
		"bedrock.dimensions",
		"chunking.strategy",
		"chunking.max_chunk_tokens",
		"mongodb.database",
	]
	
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
	
	# (key_path, min, max, must_be_int)
	NUMERIC_RANGES = [
		("bedrock.dimensions", 1, None, True),
		("chunking.max_chunk_tokens", 1, None, True),
		("chunking.overlap_tokens", 0, None, True),
		("limits.max_concurrent_per_user", 1, None, True),
		("limits.max_file_size_mb", 1, None, True),
		("limits.storage_limit_mb", 1, None, True),
		("limits.document_limit", 1, None, True),
	]
	
	@classmethod
	def validate_all(cls, config: Dict[str, Any]) -> Dict[str, Any]:
		"""Run base validation, wrapping ValueError into ConfigurationError."""
		try:
			return super().validate_all(config, logger)
		except ValueError as e:
			raise ConfigurationError(str(e)) from e
