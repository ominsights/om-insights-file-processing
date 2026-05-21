import sys
import types
from types import SimpleNamespace

import pytest

from file_processor.bootstrap.validation import validate_worker_configuration
from file_processor.factories.embedder import create_embedder
from file_processor.factories.parser import (
	create_llamaparse_parser,
	select_parser,
)
from file_processor.exceptions import ConfigurationError


class ConfigValue:
	def __init__(self, value):
		self.value = value

	def __call__(self):
		return self.value


def make_validation_container(
	*,
	provider="openai",
	model="text-embedding-3-small",
	dimensions=1536,
	bedrock_model=None,
	bedrock_dimensions=1024,
	s3_bucket="documents",
	parser_provider="basic_text",
	allowed_parser_providers="",
):
	return SimpleNamespace(
		worker_config=SimpleNamespace(
			s3=SimpleNamespace(documents_bucket=ConfigValue(s3_bucket)),
			embedding=SimpleNamespace(
				provider=ConfigValue(provider),
				model=ConfigValue(model),
				dimensions=ConfigValue(dimensions),
			),
			bedrock=SimpleNamespace(
				model_id=ConfigValue(bedrock_model),
				dimensions=ConfigValue(bedrock_dimensions),
			),
			parser=SimpleNamespace(provider=ConfigValue(parser_provider)),
			guardrails=SimpleNamespace(
				required_embedding_provider=ConfigValue(""),
				required_embedding_model=ConfigValue(""),
				required_embedding_dimensions=ConfigValue(0),
				allowed_parser_providers=ConfigValue(allowed_parser_providers),
			),
		)
	)


def test_default_embedding_config_uses_openai_small(monkeypatch):
	monkeypatch.delenv("EMBEDDING_PROVIDER", raising=False)
	monkeypatch.delenv("OPENAI_EMBEDDING_MODEL", raising=False)
	monkeypatch.setenv("OPENAI_API_KEY", "test-key")

	embedder = create_embedder(
		{"embedding": {"provider": "openai", "model": "text-embedding-3-small"}}
	)

	assert embedder.__class__.__name__ == "OpenAIEmbedder"
	assert embedder.model == "text-embedding-3-small"


def test_openai_embedding_model_env_override(monkeypatch):
	monkeypatch.delenv("EMBEDDING_PROVIDER", raising=False)
	monkeypatch.setenv("OPENAI_API_KEY", "test-key")
	monkeypatch.setenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-large")

	embedder = create_embedder(
		{"embedding": {"provider": "openai", "model": "text-embedding-3-small"}}
	)

	assert embedder.__class__.__name__ == "OpenAIEmbedder"
	assert embedder.model == "text-embedding-3-large"


def test_openai_embedding_timeout_comes_from_config(monkeypatch):
	monkeypatch.delenv("EMBEDDING_PROVIDER", raising=False)
	monkeypatch.delenv("OPENAI_EMBEDDING_MODEL", raising=False)
	monkeypatch.setenv("OPENAI_API_KEY", "test-key")

	embedder = create_embedder(
		{
			"embedding": {
				"provider": "openai",
				"model": "text-embedding-3-small",
				"timeout_seconds": 45,
			}
		}
	)

	assert embedder.timeout_seconds == 45


def test_openai_embedding_batch_size_comes_from_config(monkeypatch):
	monkeypatch.delenv("EMBEDDING_PROVIDER", raising=False)
	monkeypatch.delenv("OPENAI_EMBEDDING_MODEL", raising=False)
	monkeypatch.setenv("OPENAI_API_KEY", "test-key")

	embedder = create_embedder(
		{
			"embedding": {
				"provider": "openai",
				"model": "text-embedding-3-small",
				"max_batch_size": 64,
			}
		}
	)

	assert embedder.max_batch_size == 64


def test_bedrock_provider_env_override_selects_bedrock_embedding_adapter(monkeypatch):
	class FakeBedrockEmbeddingAdapter:
		def __init__(self, bedrock_client, config):
			self.bedrock_client = bedrock_client
			self.config = config

	class FakeAwsClients:
		bedrock_client = "fake-bedrock-client"

	bedrock_module = types.ModuleType("file_processor.adapters.embeddings.bedrock")
	bedrock_module.BedrockEmbeddingAdapter = FakeBedrockEmbeddingAdapter

	monkeypatch.setitem(sys.modules, "file_processor.adapters.embeddings.bedrock", bedrock_module)
	monkeypatch.setenv("EMBEDDING_PROVIDER", "bedrock")

	embedder = create_embedder(
		{"embedding": {"provider": "openai", "model": "text-embedding-3-small"}},
		aws_clients=FakeAwsClients(),
	)

	assert isinstance(embedder, FakeBedrockEmbeddingAdapter)
	assert embedder.bedrock_client == "fake-bedrock-client"


def test_bedrock_provider_uses_deferred_aws_clients_provider(monkeypatch):
	class FakeBedrockEmbeddingAdapter:
		def __init__(self, bedrock_client, config):
			self.bedrock_client = bedrock_client
			self.config = config

	class FakeAwsClients:
		bedrock_client = "deferred-bedrock-client"

	bedrock_module = types.ModuleType("file_processor.adapters.embeddings.bedrock")
	bedrock_module.BedrockEmbeddingAdapter = FakeBedrockEmbeddingAdapter

	monkeypatch.setitem(sys.modules, "file_processor.adapters.embeddings.bedrock", bedrock_module)
	monkeypatch.setenv("EMBEDDING_PROVIDER", "bedrock")

	embedder = create_embedder(
		{"embedding": {"provider": "openai", "model": "text-embedding-3-small"}},
		aws_clients=lambda: FakeAwsClients(),
	)

	assert isinstance(embedder, FakeBedrockEmbeddingAdapter)
	assert embedder.bedrock_client == "deferred-bedrock-client"


def test_openai_provider_does_not_resolve_deferred_aws_clients(monkeypatch):
	monkeypatch.delenv("EMBEDDING_PROVIDER", raising=False)
	monkeypatch.delenv("OPENAI_EMBEDDING_MODEL", raising=False)
	monkeypatch.setenv("OPENAI_API_KEY", "test-key")

	def fail_if_called():
		raise AssertionError("AWS clients should not be resolved for OpenAI embeddings")

	embedder = create_embedder(
		{"embedding": {"provider": "openai", "model": "text-embedding-3-small"}},
		aws_clients=fail_if_called,
	)

	assert embedder.__class__.__name__ == "OpenAIEmbedder"


def test_openai_validation_does_not_require_bedrock_model():
	container = make_validation_container(provider="openai", bedrock_model=None)

	validate_worker_configuration(container, is_local_override=False)


def test_bedrock_validation_requires_bedrock_model():
	container = make_validation_container(provider="bedrock", bedrock_model=None)

	with pytest.raises(ConfigurationError):
		validate_worker_configuration(container, is_local_override=False)


def test_required_embedding_provider_guard_fails_fast():
	container = make_validation_container(provider="openai", bedrock_model=None)
	container.worker_config.guardrails.required_embedding_provider = ConfigValue("bedrock")

	with pytest.raises(ConfigurationError) as exc:
		validate_worker_configuration(container, is_local_override=False)

	assert exc.value.details["required_provider"] == "bedrock"
	assert exc.value.details["actual_provider"] == "openai"


def test_parser_provider_basic_text_forces_local_parser(monkeypatch):
	monkeypatch.delenv("LLAMAPARSE_API_KEY", raising=False)
	monkeypatch.delenv("LLAMAPARSE_SECRET_NAME", raising=False)

	parser = select_parser(
		llamaparse="llama",
		basic_text="basic",
		config={"parser": {"provider": "basic_text"}},
	)

	assert parser == "basic"


def test_llamaparse_parser_receives_configured_timeout(monkeypatch):
	monkeypatch.setenv("LLAMAPARSE_API_KEY", "test-key")

	parser = create_llamaparse_parser(
		{
			"llamaparse": {
				"result_type": "markdown",
				"language": "en",
				"num_workers": 4,
				"skip_diagonal_text": True,
				"page_separator": "---PAGE_BREAK---",
				"timeout_seconds": 180,
				"verbose": False,
			}
		}
	)

	assert parser.timeout_seconds == 180


def test_parser_provider_basic_text_does_not_resolve_managed_parser(monkeypatch):
	monkeypatch.setenv("LLAMAPARSE_SECRET_NAME", "configured-but-not-used")

	def fail_if_resolved():
		raise AssertionError("LlamaParse provider should not be resolved when basic_text is selected")

	parser = select_parser(
		llamaparse=fail_if_resolved,
		basic_text=lambda: "basic",
		config={"parser": {"provider": "basic_text"}},
	)

	assert parser == "basic"


def test_parser_provider_allowlist_blocks_llamaparse(monkeypatch):
	monkeypatch.setenv("LLAMAPARSE_API_KEY", "test-key")

	with pytest.raises(ConfigurationError) as exc:
		select_parser(
			llamaparse="llama",
			basic_text="basic",
			config={
				"parser": {"provider": "llamaparse"},
				"guardrails": {"allowed_parser_providers": "basic_text"},
			},
		)

	assert exc.value.details["provider"] == "llamaparse"
	assert exc.value.details["allowed"] == ["basic_text"]


def test_parser_provider_llamaparse_requires_credentials(monkeypatch):
	monkeypatch.delenv("LLAMAPARSE_API_KEY", raising=False)
	monkeypatch.delenv("LLAMAPARSE_SECRET_NAME", raising=False)

	with pytest.raises(ConfigurationError):
		select_parser(
			llamaparse="llama",
			basic_text="basic",
			config={"parser": {"provider": "llamaparse"}},
		)


def test_parser_provider_auto_preserves_llamaparse_when_credentials_exist(monkeypatch):
	monkeypatch.setenv("LLAMAPARSE_SECRET_NAME", "ominsights/prod/llamaparse-api-key")

	parser = select_parser(
		llamaparse="llama",
		basic_text="basic",
		config={"parser": {"provider": "auto"}},
	)

	assert parser == "llama"


def test_non_local_parser_allowlist_blocks_auto_when_prod_requires_basic_text():
	container = make_validation_container(
		parser_provider="auto",
		allowed_parser_providers="basic_text",
	)

	with pytest.raises(ConfigurationError) as exc:
		validate_worker_configuration(container, is_local_override=False)

	assert exc.value.details["provider"] == "auto"


def test_embedding_dimension_contract_catches_openai_model_mismatch():
	container = make_validation_container(
		provider="openai",
		model="text-embedding-3-large",
		dimensions=1536,
	)

	with pytest.raises(ConfigurationError) as exc:
		validate_worker_configuration(container, is_local_override=False)

	assert exc.value.details["expected_dimensions"] == 3072
	assert exc.value.details["actual_dimensions"] == 1536


def test_required_embedding_model_guard_fails_fast():
	container = make_validation_container(provider="openai", model="text-embedding-3-small")
	container.worker_config.guardrails.required_embedding_model = ConfigValue("text-embedding-3-large")

	with pytest.raises(ConfigurationError) as exc:
		validate_worker_configuration(container, is_local_override=False)

	assert exc.value.details["required_model"] == "text-embedding-3-large"
	assert exc.value.details["actual_model"] == "text-embedding-3-small"


def test_required_embedding_dimensions_guard_fails_fast():
	container = make_validation_container(provider="openai", dimensions=1536)
	container.worker_config.guardrails.required_embedding_dimensions = ConfigValue(1024)

	with pytest.raises(ConfigurationError) as exc:
		validate_worker_configuration(container, is_local_override=False)

	assert exc.value.details["required_dimensions"] == 1024
	assert exc.value.details["actual_dimensions"] == 1536
