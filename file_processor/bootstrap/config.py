"""Config loading helpers for File Processing composition roots."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

STRICT_ENVIRONMENTS = {"stage", "staging", "prod", "production"}


def worker_config_path() -> str:
	return str(_file_processor_root() / "config" / "processing_lambdas_config" / "document_worker_config.yaml")


def router_config_path() -> str:
	return str(_file_processor_root() / "config" / "processing_lambdas_config" / "document_router_config.yaml")


def is_local_environment() -> bool:
	return os.environ.get("ENVIRONMENT", "dev").strip().lower() == "local"


def is_strict_environment() -> bool:
	return os.environ.get("ENVIRONMENT", "dev").strip().lower() in STRICT_ENVIRONMENTS


def has_mongodb_connection_config() -> bool:
	return bool(os.environ.get("MONGODB_URI") or os.environ.get("MONGODB_SECRET_NAME"))


def build_router_overrides() -> dict[str, Any]:
	overrides: dict[str, Any] = {}
	if os.getenv("WORKER_QUEUE_URL"):
		overrides.setdefault("sqs", {})["worker_queue_url"] = os.getenv("WORKER_QUEUE_URL")
	if os.getenv("S3_DOCUMENTS_BUCKET"):
		overrides.setdefault("s3", {})["documents_bucket"] = os.getenv("S3_DOCUMENTS_BUCKET")
	if os.getenv("MONGODB_DATABASE"):
		overrides.setdefault("mongodb", {})["database"] = os.getenv("MONGODB_DATABASE")
	return overrides


def build_worker_overrides() -> dict[str, Any]:
	overrides: dict[str, Any] = {}
	_string_overrides = {
		"PARSER_PROVIDER": ("parser", "provider"),
		"EMBEDDING_PROVIDER": ("embedding", "provider"),
		"OPENAI_EMBEDDING_MODEL": ("embedding", "model"),
		"S3_DOCUMENTS_BUCKET": ("s3", "documents_bucket"),
		"S3_VECTORS_BUCKET": ("s3_vectors", "bucket"),
		"BEDROCK_MODEL_ID": ("bedrock", "model_id"),
		"MONGODB_DATABASE": ("mongodb", "database"),
		"REQUIRED_EMBEDDING_PROVIDER": ("guardrails", "required_embedding_provider"),
		"REQUIRED_EMBEDDING_MODEL": ("guardrails", "required_embedding_model"),
		"ALLOWED_PARSER_PROVIDERS": ("guardrails", "allowed_parser_providers"),
	}
	for env_name, (section, key) in _string_overrides.items():
		if os.getenv(env_name):
			overrides.setdefault(section, {})[key] = os.getenv(env_name)
	_int_overrides = {
		"EMBEDDING_DIMENSIONS": ("embedding", "dimensions"),
		"BEDROCK_DIMENSIONS": ("bedrock", "dimensions"),
		"REQUIRED_EMBEDDING_DIMENSIONS": ("guardrails", "required_embedding_dimensions"),
	}
	for env_name, (section, key) in _int_overrides.items():
		if os.getenv(env_name):
			overrides.setdefault(section, {})[key] = int(os.getenv(env_name) or "0")
	return overrides


def get_config_value(config: Any, key_path: str, default: Any = None) -> Any:
	"""Resolve nested values from dicts, SimpleNamespaces, or DI Configuration."""
	if hasattr(config, "get") and not isinstance(config, dict):
		try:
			value = config.get(key_path)
			if value is not None:
				return value
		except Exception:
			pass

	value = config
	for key in key_path.split("."):
		if isinstance(value, dict):
			value = value.get(key)
		elif hasattr(value, key):
			value = getattr(value, key)
		else:
			return default
		if value is None:
			return default

	if callable(value) and not isinstance(value, (str, bytes)):
		try:
			resolved = value()
			return resolved if resolved is not None else default
		except Exception:
			return default
	return value


def int_config_value(config: Any, key_path: str, default: int = 0) -> int:
	try:
		return int(get_config_value(config, key_path, default) or default)
	except (TypeError, ValueError):
		return default


def resolve_provider(provider_or_value: Any) -> Any:
	if callable(provider_or_value) and not isinstance(provider_or_value, (str, bytes)):
		return provider_or_value()
	return provider_or_value


def canonical_parser_provider(provider: str) -> str:
	value = str(provider or "auto").strip().lower()
	return {
		"basic": "basic_text",
		"local": "basic_text",
		"llama_parse": "llamaparse",
	}.get(value, value)


def csv_values(value: Any) -> list[str]:
	if value is None:
		return []
	raw_values = value if isinstance(value, (list, tuple, set)) else str(value).split(",")
	return [str(item).strip().lower() for item in raw_values if str(item).strip()]


def allowed_parser_providers(config: Any) -> set[str]:
	return {
		canonical_parser_provider(item)
		for item in csv_values(get_config_value(config, "guardrails.allowed_parser_providers", ""))
	}


def _file_processor_root() -> Path:
	return Path(__file__).resolve().parents[1]
