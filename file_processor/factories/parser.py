"""Parser adapter factory for FP worker composition."""

from __future__ import annotations

import os
from typing import Any

from file_processor.bootstrap.config import get_config_value, resolve_provider
from file_processor.bootstrap.validation import validate_parser_provider_allowed
from file_processor.exceptions import ConfigurationError
from shared_layer.logging import StructuredLogger
from shared_layer.secrets import load_secret_value

logger = StructuredLogger.get_logger("fp-parser-factory")


def create_llamaparse_parser(config: Any) -> Any:
	"""Create the managed parser only when selected."""
	from file_processor.adapters.parsers import LlamaParseParser

	api_key = os.environ.get("LLAMAPARSE_API_KEY") or load_secret_value("LLAMAPARSE_SECRET_NAME") or ""
	return LlamaParseParser(
		api_key=api_key,
		result_type=get_config_value(config, "llamaparse.result_type", "markdown"),
		language=get_config_value(config, "llamaparse.language", "en"),
		num_workers=int(get_config_value(config, "llamaparse.num_workers", 4)),
		skip_diagonal_text=bool(get_config_value(config, "llamaparse.skip_diagonal_text", True)),
		page_separator=get_config_value(config, "llamaparse.page_separator", "---PAGE_BREAK---"),
		timeout_seconds=int(get_config_value(config, "llamaparse.timeout_seconds", 240)),
		verbose=bool(get_config_value(config, "llamaparse.verbose", False)),
	)


def select_parser(llamaparse: Any, basic_text: Any, config: Any) -> Any:
	"""Select parser from config/env while preserving the current auto fallback."""
	provider = str(get_config_value(config, "parser.provider", "auto") or "auto").lower()
	validate_parser_provider_allowed(provider, config)
	credentials_available = bool(os.environ.get("LLAMAPARSE_API_KEY") or os.environ.get("LLAMAPARSE_SECRET_NAME"))

	if provider in {"basic_text", "basic", "local"}:
		logger.info("Using BasicTextParser", component="WorkerContainer", parser_provider=provider)
		return resolve_provider(basic_text)

	if provider in {"llamaparse", "llama_parse"}:
		if not credentials_available:
			raise ConfigurationError(
				message="LlamaParse parser selected but credentials are not configured",
				details={"config_key": "parser.provider", "provider": provider},
			)
		logger.info("Using LlamaParseParser", component="WorkerContainer", parser_provider=provider)
		return resolve_provider(llamaparse)

	if provider != "auto":
		raise ConfigurationError(
			message=f"Unsupported parser provider: {provider}",
			details={"config_key": "parser.provider", "provider": provider},
		)

	if credentials_available:
		logger.info("Using LlamaParseParser", component="WorkerContainer")
		return resolve_provider(llamaparse)
	logger.warning("Using BasicTextParser fallback; managed parser credentials are not configured.", component="WorkerContainer")
	return resolve_provider(basic_text)
