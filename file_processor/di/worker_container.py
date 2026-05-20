"""Compatibility exports for the Worker Lambda container.

The active composition root lives in `file_processor.lambdas.worker`. Keep this
module as a stable import path for existing tests, local app wiring, and older
agents while new Lambda code imports from `lambdas/worker` directly.
"""

from file_processor.bootstrap.config import (
	build_worker_overrides as _build_worker_overrides,
	get_config_value as _get_config_value,
	is_local_environment,
)
from file_processor.bootstrap.validation import (
	BEDROCK_TITAN_ALLOWED_DIMENSIONS as _BEDROCK_TITAN_ALLOWED_DIMENSIONS,
	OPENAI_EMBEDDING_DIMENSIONS as _OPENAI_EMBEDDING_DIMENSIONS,
	embedding_model_for_provider as _embedding_model_for_provider,
	expected_embedding_dimensions as _expected_embedding_dimensions,
	int_config_value as _int_config_value,
	validate_embedding_contract as _validate_embedding_contract,
	validate_parser_provider_allowed as _validate_parser_provider_allowed,
	validate_worker_configuration as _validate_worker_configuration,
)
from file_processor.factories.embedder import create_embedder as _create_embedder
from file_processor.factories.parser import create_llamaparse_parser as _create_llamaparse_parser
from file_processor.factories.parser import select_parser as _select_parser
from file_processor.factories.storage import create_storage_adapter as _create_storage_adapter
from file_processor.factories.vector_stores import create_vector_stores as _create_vector_stores
from file_processor.lambdas.worker.container import WorkerContainer

_IS_LOCAL = is_local_environment()


def validate_worker_configuration(container: WorkerContainer) -> None:
	"""Validate Worker config while preserving the old test monkeypatch seam."""
	return _validate_worker_configuration(container, is_local_override=_IS_LOCAL)


__all__ = [
	"WorkerContainer",
	"validate_worker_configuration",
	"_IS_LOCAL",
	"_build_worker_overrides",
	"_get_config_value",
	"_create_embedder",
	"_create_llamaparse_parser",
	"_create_storage_adapter",
	"_create_vector_stores",
	"_select_parser",
	"_validate_parser_provider_allowed",
	"_validate_embedding_contract",
	"_embedding_model_for_provider",
	"_expected_embedding_dimensions",
	"_int_config_value",
	"_OPENAI_EMBEDDING_DIMENSIONS",
	"_BEDROCK_TITAN_ALLOWED_DIMENSIONS",
]
