# file_processor/di/worker_container.py
"""
Worker Lambda DI Container.

Heavy container for document processing pipeline.
Includes all processing components (parser, chunker, embedder, vector stores).

Responsibilities:
  - Parser (LlamaParse primary, BasicText fallback)
  - Chunker (header-based + recursive)
  - Embedder (provider selected from config/env)
  - Storage (S3 in prod, LocalStorageAdapter in local — Lesson 21)
  - Vector Stores (MongoDB + S3 Vectors dual-write)
  - Document Processor (orchestrates pipeline)
  - Vertical Config Loader (for vertical-specific settings)

ALL values come from document_worker_config.yaml — nothing hardcoded (Lesson 7).
Vertical-specific settings (parsing, chunking, vectors) from verticals_config.yaml.
Follows Context Engine DI patterns (Lesson 3).

Environment-based adapter selection (Lesson 21):
  ENVIRONMENT=local → LocalStorageAdapter
  ENVIRONMENT=dev/prod → S3Adapter
  EMBEDDING_PROVIDER controls OpenAI vs Bedrock in every environment
  PARSER_PROVIDER controls parser selection without changing pipeline code
"""
import os
import json

import boto3
from dependency_injector import containers, providers

from file_processor.chunking import DocumentChunker
from file_processor.config.vertical_loader import VerticalConfigLoader
from file_processor.exceptions import ConfigurationError
from file_processor.parsing import LlamaParseParser, BasicTextParser
from file_processor.processing.pipeline import DocumentProcessor
from file_processor.services.worker_service import WorkerService
from file_processor.storage.mongodb_store import MongoDBVectorStore
from shared_layer.logging import StructuredLogger

logger=StructuredLogger.get_logger("worker-container")

# ── Config path ────────────────────────────────────────────────────────────
_CONFIG_PATH=os.path.join(os.path.dirname(__file__), "..", "config", "processing_lambdas_config",
	"document_worker_config.yaml", )

_IS_LOCAL=os.environ.get("ENVIRONMENT", "dev").lower()=="local"
_STRICT_ENVIRONMENTS={"stage", "staging", "prod", "production"}
_OPENAI_EMBEDDING_DIMENSIONS={
	"text-embedding-3-small": 1536,
	"text-embedding-3-large": 3072,
	"text-embedding-ada-002": 1536,
}
_BEDROCK_TITAN_ALLOWED_DIMENSIONS={256, 512, 1024}


def _is_strict_environment() -> bool:
	return os.environ.get("ENVIRONMENT", "dev").strip().lower() in _STRICT_ENVIRONMENTS


def _has_mongodb_connection_config() -> bool:
	return bool(os.environ.get("MONGODB_URI") or os.environ.get("MONGODB_SECRET_NAME"))


def _build_worker_overrides():
	overrides={}
	if os.getenv("PARSER_PROVIDER"):
		overrides.setdefault("parser", {})["provider"]=os.getenv("PARSER_PROVIDER")
	if os.getenv("EMBEDDING_PROVIDER"):
		overrides.setdefault("embedding", {})["provider"]=os.getenv("EMBEDDING_PROVIDER")
	if os.getenv("OPENAI_EMBEDDING_MODEL"):
		overrides.setdefault("embedding", {})["model"]=os.getenv("OPENAI_EMBEDDING_MODEL")
	if os.getenv("EMBEDDING_DIMENSIONS"):
		overrides.setdefault("embedding", {})["dimensions"]=int(os.getenv("EMBEDDING_DIMENSIONS"))
	if os.getenv("S3_DOCUMENTS_BUCKET"):
		overrides.setdefault("s3", {})["documents_bucket"]=os.getenv("S3_DOCUMENTS_BUCKET")
	if os.getenv("S3_VECTORS_BUCKET"):
		overrides.setdefault("s3_vectors", {})["bucket"]=os.getenv("S3_VECTORS_BUCKET")
	if os.getenv("BEDROCK_MODEL_ID"):
		overrides.setdefault("bedrock", {})["model_id"]=os.getenv("BEDROCK_MODEL_ID")
	if os.getenv("BEDROCK_DIMENSIONS"):
		overrides.setdefault("bedrock", {})["dimensions"]=int(os.getenv("BEDROCK_DIMENSIONS"))
	if os.getenv("MONGODB_DATABASE"):
		overrides.setdefault("mongodb", {})["database"]=os.getenv("MONGODB_DATABASE")
	if os.getenv("REQUIRED_EMBEDDING_PROVIDER"):
		overrides.setdefault("guardrails", {})["required_embedding_provider"]=os.getenv("REQUIRED_EMBEDDING_PROVIDER")
	if os.getenv("REQUIRED_EMBEDDING_MODEL"):
		overrides.setdefault("guardrails", {})["required_embedding_model"]=os.getenv("REQUIRED_EMBEDDING_MODEL")
	if os.getenv("REQUIRED_EMBEDDING_DIMENSIONS"):
		overrides.setdefault("guardrails", {})["required_embedding_dimensions"]=int(
			os.getenv("REQUIRED_EMBEDDING_DIMENSIONS")
		)
	if os.getenv("ALLOWED_PARSER_PROVIDERS"):
		overrides.setdefault("guardrails", {})["allowed_parser_providers"]=os.getenv("ALLOWED_PARSER_PROVIDERS")
	return overrides


def _get_config_value(config, key_path: str, default=None):
	value=config
	for key in key_path.split("."):
		if isinstance(value, dict):
			value=value.get(key)
		elif hasattr(value, key):
			value=getattr(value, key)
		else:
			return default
		if value is None:
			return default
	if callable(value) and not isinstance(value, (str, bytes)):
		try:
			resolved=value()
			return resolved if resolved is not None else default
		except Exception:
			return default
	return value


def _create_mongo_client(config):
	"""Create MongoDB client from config.

	Priority:
	  1. MONGODB_URI environment variable
	  2. config mongodb.default_uri
	"""
	import certifi
	import pymongo
	
	uri=os.environ.get("MONGODB_URI") or _load_secret_value("MONGODB_SECRET_NAME") or config.get(
		"mongodb", {}
	).get("default_uri", "mongodb://localhost:27017")
	logger.info("Connecting to MongoDB", component="WorkerContainer",
		uri_source="env" if os.environ.get("MONGODB_URI") else "config", )
	return pymongo.MongoClient(uri, tlsCAFile=certifi.where())


def _create_storage_adapter(config):
	"""Create storage adapter based on environment.

	Local: LocalStorageAdapter (reads/writes local disk)
	Prod:  S3Adapter (reads/writes AWS S3)
	"""
	if _IS_LOCAL:
		from file_processor.storage.local_storage_adapter import LocalStorageAdapter
		base_dir=os.environ.get("LOCAL_UPLOAD_DIR", "../om-insights-business-service/uploads/documents")
		logger.info("Using LocalStorageAdapter", component="WorkerContainer", base_dir=base_dir)
		return LocalStorageAdapter(base_dir=base_dir, config=config)
	else:
		from file_processor.storage.s3_adapter import S3Adapter
		logger.info("Using S3Adapter", component="WorkerContainer")
		return S3Adapter(config=config)


def _create_embedder(config):
	"""Create embedder from embedding provider config/env.

	EMBEDDING_PROVIDER=openai → OpenAIEmbedder (any environment)
	EMBEDDING_PROVIDER=bedrock → BedrockEmbeddingAdapter (any environment)
	No override: OpenAI text-embedding-3-small, matching current MCP query-time default
	"""
	provider=str(os.environ.get("EMBEDDING_PROVIDER") or _get_config_value(config, "embedding.provider", "openai")).lower()
	
	if provider == "openai":
		from file_processor.processing.openai_embedder import OpenAIEmbedder
		# Load API key from env var or Secrets Manager
		api_key = os.environ.get("OPENAI_API_KEY") or _load_secret_value("OPENAI_API_KEY_SECRET_NAME") or ""
		model=os.environ.get("OPENAI_EMBEDDING_MODEL") or _get_config_value(
			config, "embedding.model", "text-embedding-3-small"
		)
		timeout_seconds=float(_get_config_value(config, "embedding.timeout_seconds", 60.0))
		max_batch_size=int(_get_config_value(config, "embedding.max_batch_size", 128))
		logger.info("Using OpenAIEmbedder", component="WorkerContainer", provider=provider, model=model,
					timeout_seconds=timeout_seconds, max_batch_size=max_batch_size)
		return OpenAIEmbedder(api_key=api_key, model=model, timeout_seconds=timeout_seconds,
							  max_batch_size=max_batch_size)
	if provider == "bedrock":
		from file_processor.processing.bedrock_adapter import BedrockEmbeddingAdapter
		from shared_layer.core_container import CoreContainer
		logger.info("Using BedrockEmbeddingAdapter", component="WorkerContainer", provider=provider)
		# CoreContainer provides the Bedrock client when the Bedrock provider is selected.
		core=CoreContainer()
		return BedrockEmbeddingAdapter(bedrock_client=core.aws_clients().bedrock_client, config=config, )
	raise ConfigurationError(
		message=f"Unsupported embedding provider: {provider}",
		details={"config_key": "embedding.provider", "provider": provider},
	)


def _create_llamaparse_parser(config):
	"""Create the managed parser only when selected.

	Keeping secret resolution inside this factory lets PARSER_PROVIDER=basic_text
	avoid LlamaParse secret/API calls for secure prod paths.
	"""
	api_key=os.environ.get("LLAMAPARSE_API_KEY") or _load_secret_value("LLAMAPARSE_SECRET_NAME") or ""
	return LlamaParseParser(
		api_key=api_key,
		result_type=_get_config_value(config, "llamaparse.result_type", "markdown"),
		language=_get_config_value(config, "llamaparse.language", "en"),
		num_workers=int(_get_config_value(config, "llamaparse.num_workers", 4)),
		skip_diagonal_text=bool(_get_config_value(config, "llamaparse.skip_diagonal_text", True)),
		page_separator=_get_config_value(config, "llamaparse.page_separator", "---PAGE_BREAK---"),
		timeout_seconds=int(_get_config_value(config, "llamaparse.timeout_seconds", 240)),
		verbose=bool(_get_config_value(config, "llamaparse.verbose", False)),
	)


def _create_vector_stores(mongo_client, config):
	"""Create vector stores list.

	Local: MongoDB only (no S3 Vectors)
	Prod:  MongoDB + S3 Vectors (dual-write)
	"""
	# List order is a runtime contract: index 0 is the authoritative primary
	# retrieval store and index 1+ are secondary/non-fatal dual-write stores.
	stores=[MongoDBVectorStore(mongo_client=mongo_client, config=config)]
	
	if not _IS_LOCAL:
		from file_processor.storage.s3_vectors_store import S3VectorsStore
		stores.append(S3VectorsStore(config=config))
		logger.info("Vector stores: MongoDB + S3Vectors", component="WorkerContainer")
	else:
		logger.info("Vector stores: MongoDB only (local mode)", component="WorkerContainer")
	
	return stores


def _resolve_provider(provider_or_value):
	if callable(provider_or_value) and not isinstance(provider_or_value, (str, bytes)):
		return provider_or_value()
	return provider_or_value


def _canonical_parser_provider(provider: str) -> str:
	"""Normalize parser-provider aliases before enforcing guardrails."""
	value=str(provider or "auto").strip().lower()
	return {
		"basic": "basic_text",
		"local": "basic_text",
		"llama_parse": "llamaparse",
	}.get(value, value)


def _csv_values(value) -> list[str]:
	"""Parse comma-delimited config/env values while accepting YAML lists."""
	if value is None:
		return []
	if isinstance(value, (list, tuple, set)):
		raw_values=value
	else:
		raw_values=str(value).split(",")
	return [str(item).strip().lower() for item in raw_values if str(item).strip()]


def _allowed_parser_providers(config) -> set[str]:
	return {_canonical_parser_provider(item) for item in _csv_values(
		_get_config_value(config, "guardrails.allowed_parser_providers", "")
	)}


def _validate_parser_provider_allowed(provider: str, config) -> None:
	"""Fail fast when prod guardrails forbid a parser provider.

	Prod legal data must not leave the AWS boundary because a LlamaParse secret
	was accidentally present. The allowlist is empty by default for local/dev
	speed and explicit in CDK for prod.
	"""
	allowed=_allowed_parser_providers(config)
	if not allowed:
		return
	canonical=_canonical_parser_provider(provider)
	if canonical not in allowed:
		raise ConfigurationError(
			message="Parser provider is not allowed by runtime guardrail",
			details={
				"config_key": "guardrails.allowed_parser_providers",
				"provider": canonical,
				"allowed": sorted(allowed),
			},
		)


def _int_config_value(config, key_path: str, default: int = 0) -> int:
	try:
		return int(_get_config_value(config, key_path, default) or default)
	except (TypeError, ValueError):
		return default


def _embedding_model_for_provider(provider: str, config) -> str:
	if provider == "openai":
		return str(_get_config_value(config, "embedding.model", "text-embedding-3-small") or "text-embedding-3-small")
	return str(_get_config_value(config, "bedrock.model_id", "amazon.titan-embed-text-v2:0") or "")


def _expected_embedding_dimensions(provider: str, config) -> int:
	model=_embedding_model_for_provider(provider, config)
	if provider == "openai":
		return _OPENAI_EMBEDDING_DIMENSIONS.get(model, 0)
	if provider == "bedrock":
		return _int_config_value(config, "bedrock.dimensions", 1024)
	return 0


def _validate_embedding_contract(provider: str, config) -> None:
	"""Validate configured dimensions/model before first prod document."""
	actual_model=_embedding_model_for_provider(provider, config)
	configured_dimensions=_int_config_value(config, "embedding.dimensions", 0)
	expected_dimensions=_expected_embedding_dimensions(provider, config)

	required_model=str(_get_config_value(config, "guardrails.required_embedding_model", "") or "")
	if required_model and actual_model != required_model:
		raise ConfigurationError(
			message="Embedding model does not match required runtime contract",
			details={
				"config_key": "guardrails.required_embedding_model",
				"required_model": required_model,
				"actual_model": actual_model,
			},
		)

	required_dimensions=_int_config_value(config, "guardrails.required_embedding_dimensions", 0)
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

	if provider == "bedrock" and configured_dimensions not in _BEDROCK_TITAN_ALLOWED_DIMENSIONS:
		raise ConfigurationError(
			message="Unsupported Bedrock Titan embedding dimensions",
			details={
				"config_key": "embedding.dimensions",
				"allowed_dimensions": sorted(_BEDROCK_TITAN_ALLOWED_DIMENSIONS),
				"actual_dimensions": configured_dimensions,
			},
		)


def _select_parser(llamaparse, basic_text, config):
	"""Select parser from config/env while preserving today's auto fallback.

	Provider alignment rule: parser choice is an adapter decision made in DI.
	The pipeline remains an agnostic shell and never branches on LlamaParse,
	Docling, Textract, or future AWS-native parsers.
	"""
	provider=str(_get_config_value(config, "parser.provider", "auto") or "auto").lower()
	_validate_parser_provider_allowed(provider, config)
	credentials_available=bool(os.environ.get("LLAMAPARSE_API_KEY") or os.environ.get("LLAMAPARSE_SECRET_NAME"))

	if provider in {"basic_text", "basic", "local"}:
		logger.info("Using BasicTextParser", component="WorkerContainer", parser_provider=provider)
		return _resolve_provider(basic_text)

	if provider in {"llamaparse", "llama_parse"}:
		if not credentials_available:
			raise ConfigurationError(
				message="LlamaParse parser selected but credentials are not configured",
				details={"config_key": "parser.provider", "provider": provider},
		)
		logger.info("Using LlamaParseParser", component="WorkerContainer", parser_provider=provider)
		return _resolve_provider(llamaparse)

	if provider!="auto":
		raise ConfigurationError(
			message=f"Unsupported parser provider: {provider}",
			details={"config_key": "parser.provider", "provider": provider},
		)

	if credentials_available:
		logger.info("Using LlamaParseParser", component="WorkerContainer")
		return _resolve_provider(llamaparse)
	logger.warning("Using BasicTextParser fallback; managed parser credentials are not configured.",
		component="WorkerContainer", )
	return _resolve_provider(basic_text)


def _load_secret_value(env_var_name: str):
	secret_name=os.environ.get(env_var_name)
	if not secret_name:
		return None
	client=boto3.client("secretsmanager", region_name=os.environ.get("AWS_REGION", "ap-south-1"))
	payload=client.get_secret_value(SecretId=secret_name).get("SecretString", "")
	if not payload:
		return None
	try:
		data=json.loads(payload)
		if isinstance(data, dict):
			return data.get("value") or data.get("secret") or payload
	except json.JSONDecodeError:
		pass
	return payload


class WorkerContainer(containers.DeclarativeContainer):
	"""
	Worker Lambda DI Container.

	Heavy container for document processing:
	- Parser (LlamaParse + BasicText fallback)
	- Chunker (header-based + recursive)
	- Embedder (OpenAI or Bedrock from config/env)
	- Storage (S3 in prod, local disk in local)
	- Vector Stores (MongoDB + S3 Vectors in prod, MongoDB only in local)
	- Document Processor (pipeline orchestrator)

	Lambda Specs (from design doc):
	  - Memory: 1024 MB
	  - Timeout: 5 min
	  - Concurrency: 20
	"""
	
	wiring_config=containers.WiringConfiguration(modules=["file_processor.src.worker_handler"])
	
	# ── Config ──────────────────────────────────────────────────────────────
	
	worker_config=providers.Configuration()
	worker_config.from_yaml(_CONFIG_PATH)
	worker_config.from_dict(_build_worker_overrides())
	
	# ── Storage Adapter (S3 or Local) ───────────────────────────────────────
	
	storage_adapter=providers.Singleton(_create_storage_adapter, config=worker_config)
	
	# ── Embedder (Bedrock or OpenAI) ────────────────────────────────────────
	
	embedder=providers.Singleton(_create_embedder, config=worker_config)
	
	# ── MongoDB Client ──────────────────────────────────────────────────────
	
	mongo_client=providers.Singleton(_create_mongo_client, config=worker_config)
	
	# ═══════════════════════════════════════════════════════════════════════
	# PARSERS
	# ═══════════════════════════════════════════════════════════════════════
	
	llamaparse_parser=providers.Factory(_create_llamaparse_parser, config=worker_config)
	
	basic_text_parser=providers.Factory(BasicTextParser)
	
	document_parser=providers.Singleton(_select_parser, llamaparse=llamaparse_parser.provider,
										basic_text=basic_text_parser.provider, config=worker_config, )
	
	# ═══════════════════════════════════════════════════════════════════════
	# CHUNKER
	# ═══════════════════════════════════════════════════════════════════════
	
	document_chunker=providers.Factory(DocumentChunker, max_chunk_tokens=worker_config.chunking.max_chunk_tokens,
		overlap_tokens=worker_config.chunking.overlap_tokens, strategy=worker_config.chunking.strategy, )
	
	# ═══════════════════════════════════════════════════════════════════════
	# VECTOR STORES
	# ═══════════════════════════════════════════════════════════════════════
	
	vector_stores=providers.Singleton(_create_vector_stores, mongo_client=mongo_client, config=worker_config, )
	
	# ═══════════════════════════════════════════════════════════════════════
	# VERTICAL CONFIG LOADER
	# ═══════════════════════════════════════════════════════════════════════
	
	vertical_config_loader=providers.Singleton(VerticalConfigLoader)
	
	# ═══════════════════════════════════════════════════════════════════════
	# DOCUMENT PROCESSOR (pipeline orchestrator)
	# ═══════════════════════════════════════════════════════════════════════
	
	document_processor=providers.Factory(DocumentProcessor, parser=document_parser, chunker=document_chunker,
		bedrock_adapter=embedder, s3_adapter=storage_adapter, mongo_client=mongo_client, vector_stores=vector_stores,
		config=worker_config, vertical_loader=vertical_config_loader, )
	
	# ═══════════════════════════════════════════════════════════════════════
	# WORKER SERVICE (business logic — injected into handler)
	# ═══════════════════════════════════════════════════════════════════════
	
	worker_service=providers.Factory(WorkerService, document_processor=document_processor, )


def validate_worker_configuration(container: WorkerContainer) -> None:
	"""Validate Worker container configuration.

	In local mode, skip managed storage/provider validation since local
	adapter paths are allowed.
	"""
	if _IS_LOCAL:
		logger.info("Local mode — skipping managed storage/provider config validation")
		return
	
	try:
		if _is_strict_environment() and not _has_mongodb_connection_config():
			raise ConfigurationError(message="MongoDB URI or secret name is required",
				details={"config_key": "mongodb.default_uri"}, )

		s3_bucket=container.worker_config.s3.documents_bucket()
		if _is_strict_environment() and not os.environ.get("S3_DOCUMENTS_BUCKET"):
			raise ConfigurationError(message="S3 documents bucket must be explicitly configured in strict environments",
				details={"config_key": "s3.documents_bucket"}, )
		if not s3_bucket:
			raise ConfigurationError(message="S3 documents bucket is required",
				details={"config_key": "s3.documents_bucket"}, )
		
		provider=str(
			_get_config_value(container.worker_config, "embedding.provider", "openai") or "openai"
		).lower()
		if provider not in {"openai", "bedrock"}:
			raise ConfigurationError(
				message=f"Unsupported embedding provider: {provider}",
				details={"config_key": "embedding.provider", "provider": provider},
			)
		required_provider=str(
			_get_config_value(container.worker_config, "guardrails.required_embedding_provider", "") or ""
		).lower()
		if required_provider and provider!=required_provider:
			raise ConfigurationError(
				message="Embedding provider does not match required runtime contract",
				details={"config_key": "guardrails.required_embedding_provider",
						 "required_provider": required_provider, "actual_provider": provider},
			)
		_validate_embedding_contract(provider, container.worker_config)
		parser_provider=str(_get_config_value(container.worker_config, "parser.provider", "auto") or "auto").lower()
		_validate_parser_provider_allowed(parser_provider, container.worker_config)
		if provider=="bedrock":
			bedrock_model=container.worker_config.bedrock.model_id()
			if not bedrock_model:
				raise ConfigurationError(message="Bedrock model ID is required",
					details={"config_key": "bedrock.model_id"}, )
		if provider=="openai" and _is_strict_environment() and not (
			os.environ.get("OPENAI_API_KEY") or os.environ.get("OPENAI_API_KEY_SECRET_NAME")
		):
			raise ConfigurationError(message="OpenAI API key or secret name is required for OpenAI embeddings",
				details={"config_key": "embedding.provider"}, )
		
		logger.info("Worker configuration validated successfully")
	except ConfigurationError:
		raise
	except Exception as e:
		raise ConfigurationError(message=f"Worker configuration validation failed: {e}", details={"error": str(e)},
			cause=e, )
