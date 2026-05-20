"""Cold-start guardrails for File Processing Lambda containers."""

from __future__ import annotations

import os
from typing import Any

from file_processor.bootstrap.config import (
	allowed_parser_providers,
	canonical_parser_provider,
	get_config_value,
	has_mongodb_connection_config,
	int_config_value,
	is_local_environment,
	is_strict_environment,
)
from file_processor.exceptions import ConfigurationError
from shared_layer.logging import StructuredLogger

logger = StructuredLogger.get_logger("fp-bootstrap-validation")

OPENAI_EMBEDDING_DIMENSIONS = {
	"text-embedding-3-small": 1536,
	"text-embedding-3-large": 3072,
	"text-embedding-ada-002": 1536,
}
BEDROCK_TITAN_ALLOWED_DIMENSIONS = {256, 512, 1024}


def validate_parser_provider_allowed(provider: str, config: Any) -> None:
	"""Fail fast when prod guardrails forbid a parser provider."""
	allowed = allowed_parser_providers(config)
	if not allowed:
		return
	canonical = canonical_parser_provider(provider)
	if canonical not in allowed:
		raise ConfigurationError(
			message="Parser provider is not allowed by runtime guardrail",
			details={
				"config_key": "guardrails.allowed_parser_providers",
				"provider": canonical,
				"allowed": sorted(allowed),
			},
		)


def embedding_model_for_provider(provider: str, config: Any) -> str:
	if provider == "openai":
		return str(get_config_value(config, "embedding.model", "text-embedding-3-small") or "text-embedding-3-small")
	return str(get_config_value(config, "bedrock.model_id", "amazon.titan-embed-text-v2:0") or "")


def expected_embedding_dimensions(provider: str, config: Any) -> int:
	model = embedding_model_for_provider(provider, config)
	if provider == "openai":
		return OPENAI_EMBEDDING_DIMENSIONS.get(model, 0)
	if provider == "bedrock":
		return int_config_value(config, "bedrock.dimensions", 1024)
	return 0


def validate_embedding_contract(provider: str, config: Any) -> None:
	actual_model = embedding_model_for_provider(provider, config)
	configured_dimensions = int_config_value(config, "embedding.dimensions", 0)
	expected_dimensions = expected_embedding_dimensions(provider, config)

	required_model = str(get_config_value(config, "guardrails.required_embedding_model", "") or "")
	if required_model and actual_model != required_model:
		raise ConfigurationError(
			message="Embedding model does not match required runtime contract",
			details={
				"config_key": "guardrails.required_embedding_model",
				"required_model": required_model,
				"actual_model": actual_model,
			},
		)

	required_dimensions = int_config_value(config, "guardrails.required_embedding_dimensions", 0)
	if required_dimensions and configured_dimensions != required_dimensions:
		raise ConfigurationError(
			message="Embedding dimensions do not match required runtime contract",
			details={
				"config_key": "guardrails.required_embedding_dimensions",
				"required_dimensions": required_dimensions,
				"actual_dimensions": configured_dimensions,
			},
		)

	if expected_dimensions and configured_dimensions and configured_dimensions != expected_dimensions:
		raise ConfigurationError(
			message="Configured embedding dimensions do not match provider/model dimensions",
			details={
				"config_key": "embedding.dimensions",
				"provider": provider,
				"model": actual_model,
				"expected_dimensions": expected_dimensions,
				"actual_dimensions": configured_dimensions,
			},
		)

	if provider == "bedrock" and configured_dimensions not in BEDROCK_TITAN_ALLOWED_DIMENSIONS:
		raise ConfigurationError(
			message="Unsupported Bedrock Titan embedding dimensions",
			details={
				"config_key": "embedding.dimensions",
				"allowed_dimensions": sorted(BEDROCK_TITAN_ALLOWED_DIMENSIONS),
				"actual_dimensions": configured_dimensions,
			},
		)


def validate_router_configuration(container: Any) -> None:
	try:
		if is_strict_environment() and not has_mongodb_connection_config():
			raise ConfigurationError(
				message="MongoDB URI or secret name is required",
				details={"config_key": "mongodb.default_uri"},
			)
		if is_strict_environment() and not os.environ.get("S3_DOCUMENTS_BUCKET"):
			raise ConfigurationError(
				message="S3 documents bucket must be explicitly configured in strict environments",
				details={"config_key": "s3.documents_bucket"},
			)
		worker_queue_url = container.router_config.sqs.worker_queue_url()
		if not worker_queue_url:
			raise ConfigurationError(
				message="Worker queue URL is required",
				details={"config_key": "sqs.worker_queue_url"},
			)
		logger.info("Router configuration validated successfully")
	except ConfigurationError:
		raise
	except Exception as exc:
		raise ConfigurationError(
			message=f"Router configuration validation failed: {exc}",
			details={"error": str(exc)},
			cause=exc,
		)


def validate_worker_configuration(container: Any, *, is_local_override: bool | None = None) -> None:
	local_mode = is_local_environment() if is_local_override is None else is_local_override
	if local_mode:
		logger.info("Local mode - skipping managed storage/provider config validation")
		return

	try:
		if is_strict_environment() and not has_mongodb_connection_config():
			raise ConfigurationError(
				message="MongoDB URI or secret name is required",
				details={"config_key": "mongodb.default_uri"},
			)

		s3_bucket = container.worker_config.s3.documents_bucket()
		if is_strict_environment() and not os.environ.get("S3_DOCUMENTS_BUCKET"):
			raise ConfigurationError(
				message="S3 documents bucket must be explicitly configured in strict environments",
				details={"config_key": "s3.documents_bucket"},
			)
		if not s3_bucket:
			raise ConfigurationError(message="S3 documents bucket is required", details={"config_key": "s3.documents_bucket"})

		provider = str(get_config_value(container.worker_config, "embedding.provider", "openai") or "openai").lower()
		if provider not in {"openai", "bedrock"}:
			raise ConfigurationError(
				message=f"Unsupported embedding provider: {provider}",
				details={"config_key": "embedding.provider", "provider": provider},
			)
		required_provider = str(
			get_config_value(container.worker_config, "guardrails.required_embedding_provider", "") or ""
		).lower()
		if required_provider and provider != required_provider:
			raise ConfigurationError(
				message="Embedding provider does not match required runtime contract",
				details={
					"config_key": "guardrails.required_embedding_provider",
					"required_provider": required_provider,
					"actual_provider": provider,
				},
			)
		validate_embedding_contract(provider, container.worker_config)
		parser_provider = str(get_config_value(container.worker_config, "parser.provider", "auto") or "auto").lower()
		validate_parser_provider_allowed(parser_provider, container.worker_config)
		if provider == "bedrock":
			bedrock_model = container.worker_config.bedrock.model_id()
			if not bedrock_model:
				raise ConfigurationError(
					message="Bedrock model ID is required",
					details={"config_key": "bedrock.model_id"},
				)
		if provider == "openai" and is_strict_environment() and not (
			os.environ.get("OPENAI_API_KEY") or os.environ.get("OPENAI_API_KEY_SECRET_NAME")
		):
			raise ConfigurationError(
				message="OpenAI API key or secret name is required for OpenAI embeddings",
				details={"config_key": "embedding.provider"},
			)
		logger.info("Worker configuration validated successfully")
	except ConfigurationError:
		raise
	except Exception as exc:
		raise ConfigurationError(
			message=f"Worker configuration validation failed: {exc}",
			details={"error": str(exc)},
			cause=exc,
		)
