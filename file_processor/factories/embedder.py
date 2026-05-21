"""Embedding adapter factory for FP worker composition."""

from __future__ import annotations

import os
from typing import Any

from file_processor.bootstrap.config import get_config_value
from file_processor.exceptions import ConfigurationError
from shared_layer.logging import StructuredLogger
from shared_layer.secrets import load_secret_value

logger = StructuredLogger.get_logger("fp-embedder-factory")


def create_embedder(config: Any, *, aws_clients: Any | None = None, bedrock_client: Any | None = None) -> Any:
	"""Create the configured embedding adapter without leaking provider logic into the pipeline."""
	provider = str(os.environ.get("EMBEDDING_PROVIDER") or get_config_value(config, "embedding.provider", "openai")).lower()
	if provider == "openai":
		from file_processor.adapters.embeddings.openai import OpenAIEmbedder

		api_key = os.environ.get("OPENAI_API_KEY") or load_secret_value("OPENAI_API_KEY_SECRET_NAME") or ""
		model = os.environ.get("OPENAI_EMBEDDING_MODEL") or get_config_value(
			config, "embedding.model", "text-embedding-3-small"
		)
		timeout_seconds = float(get_config_value(config, "embedding.timeout_seconds", 60.0))
		max_batch_size = int(get_config_value(config, "embedding.max_batch_size", 128))
		logger.info(
			"Using OpenAIEmbedder",
			component="WorkerContainer",
			provider=provider,
			model=model,
			timeout_seconds=timeout_seconds,
			max_batch_size=max_batch_size,
		)
		return OpenAIEmbedder(
			api_key=api_key,
			model=model,
			timeout_seconds=timeout_seconds,
			max_batch_size=max_batch_size,
		)

	if provider == "bedrock":
		from file_processor.adapters.embeddings.bedrock import BedrockEmbeddingAdapter

		logger.info("Using BedrockEmbeddingAdapter", component="WorkerContainer", provider=provider)
		resolved_bedrock_client = _resolve_bedrock_client(aws_clients=aws_clients, bedrock_client=bedrock_client)
		return BedrockEmbeddingAdapter(bedrock_client=resolved_bedrock_client, config=config)

	raise ConfigurationError(
		message=f"Unsupported embedding provider: {provider}",
		details={"config_key": "embedding.provider", "provider": provider},
	)


def _resolve_bedrock_client(*, aws_clients: Any | None, bedrock_client: Any | None) -> Any:
	if bedrock_client is not None:
		return bedrock_client() if callable(bedrock_client) else bedrock_client
	if aws_clients is None:
		raise ConfigurationError(
			message="Bedrock embedding provider requires an injected AWS client provider",
			details={"config_key": "embedding.provider", "provider": "bedrock"},
		)
	resolved_clients = aws_clients() if callable(aws_clients) else aws_clients
	return resolved_clients.bedrock_client
