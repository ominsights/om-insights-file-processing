import sys
import types
from types import SimpleNamespace

import pytest

import file_processor.di.worker_container as worker_container
from file_processor.di.worker_container import _create_embedder, validate_worker_configuration
from file_processor.exceptions import ConfigurationError


class ConfigValue:
	def __init__(self, value):
		self.value = value

	def __call__(self):
		return self.value


def make_validation_container(*, provider="openai", bedrock_model=None, s3_bucket="documents"):
	return SimpleNamespace(
		worker_config=SimpleNamespace(
			s3=SimpleNamespace(documents_bucket=ConfigValue(s3_bucket)),
			embedding=SimpleNamespace(provider=ConfigValue(provider)),
			bedrock=SimpleNamespace(model_id=ConfigValue(bedrock_model)),
		)
	)


def test_default_embedding_config_uses_openai_small(monkeypatch):
	monkeypatch.delenv("EMBEDDING_PROVIDER", raising=False)
	monkeypatch.delenv("OPENAI_EMBEDDING_MODEL", raising=False)
	monkeypatch.setenv("OPENAI_API_KEY", "test-key")

	embedder = _create_embedder(
		{"embedding": {"provider": "openai", "model": "text-embedding-3-small"}}
	)

	assert embedder.__class__.__name__ == "OpenAIEmbedder"
	assert embedder.model == "text-embedding-3-small"


def test_openai_embedding_model_env_override(monkeypatch):
	monkeypatch.delenv("EMBEDDING_PROVIDER", raising=False)
	monkeypatch.setenv("OPENAI_API_KEY", "test-key")
	monkeypatch.setenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-large")

	embedder = _create_embedder(
		{"embedding": {"provider": "openai", "model": "text-embedding-3-small"}}
	)

	assert embedder.__class__.__name__ == "OpenAIEmbedder"
	assert embedder.model == "text-embedding-3-large"


def test_bedrock_provider_env_override_selects_bedrock_adapter(monkeypatch):
	class FakeBedrockEmbeddingAdapter:
		def __init__(self, bedrock_client, config):
			self.bedrock_client = bedrock_client
			self.config = config

	class FakeAwsClients:
		bedrock_client = "fake-bedrock-client"

	class FakeCoreContainer:
		def aws_clients(self):
			return FakeAwsClients()

	bedrock_module = types.ModuleType("shared_layer.aws.adapters.bedrock_adapter")
	bedrock_module.BedrockEmbeddingAdapter = FakeBedrockEmbeddingAdapter
	core_container_module = types.ModuleType("shared_layer.core_container")
	core_container_module.CoreContainer = FakeCoreContainer

	monkeypatch.setitem(sys.modules, "shared_layer.aws.adapters.bedrock_adapter", bedrock_module)
	monkeypatch.setitem(sys.modules, "shared_layer.core_container", core_container_module)
	monkeypatch.setenv("EMBEDDING_PROVIDER", "bedrock")

	embedder = _create_embedder(
		{"embedding": {"provider": "openai", "model": "text-embedding-3-small"}}
	)

	assert isinstance(embedder, FakeBedrockEmbeddingAdapter)
	assert embedder.bedrock_client == "fake-bedrock-client"


def test_openai_validation_does_not_require_bedrock_model(monkeypatch):
	monkeypatch.setattr(worker_container, "_IS_LOCAL", False)
	container = make_validation_container(provider="openai", bedrock_model=None)

	validate_worker_configuration(container)


def test_bedrock_validation_requires_bedrock_model(monkeypatch):
	monkeypatch.setattr(worker_container, "_IS_LOCAL", False)
	container = make_validation_container(provider="bedrock", bedrock_model=None)

	with pytest.raises(ConfigurationError):
		validate_worker_configuration(container)
