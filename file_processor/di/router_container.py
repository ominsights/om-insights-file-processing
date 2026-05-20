"""Compatibility exports for the Router Lambda container."""

from file_processor.bootstrap.config import build_router_overrides as _build_router_overrides
from file_processor.bootstrap.config import get_config_value as _get_config_value
from file_processor.bootstrap.config import has_mongodb_connection_config as _has_mongodb_connection_config
from file_processor.bootstrap.config import is_strict_environment as _is_strict_environment
from file_processor.bootstrap.validation import validate_router_configuration
from file_processor.lambdas.router.container import RouterContainer

__all__ = [
	"RouterContainer",
	"validate_router_configuration",
	"_build_router_overrides",
	"_get_config_value",
	"_has_mongodb_connection_config",
	"_is_strict_environment",
]
