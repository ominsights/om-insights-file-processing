import pytest

from file_processor.config.validator import ConfigValidator
from file_processor.exceptions import ConfigurationError


def base_config():
	return {
		"s3": {"documents_bucket": "documents"},
		"embedding": {
			"provider": "openai",
			"model": "text-embedding-3-small",
			"dimensions": 1536,
		},
		"chunking": {"strategy": "header_based", "max_chunk_tokens": 500},
		"mongodb": {"database": "business-service"},
	}


def test_openai_config_validation_does_not_require_bedrock_block():
	validated = ConfigValidator.validate_all(base_config())

	assert validated["embedding"]["provider"] == "openai"


def test_bedrock_config_validation_requires_bedrock_model():
	config = base_config()
	config["embedding"]["provider"] = "bedrock"

	with pytest.raises(ConfigurationError):
		ConfigValidator.validate_all(config)
