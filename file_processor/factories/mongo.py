"""MongoDB client factory for FP containers."""

from __future__ import annotations

from typing import Any

from file_processor.bootstrap.config import get_config_value
from shared_layer.logging import StructuredLogger
from shared_layer.mongodb.client_factory import create_mongo_client

logger = StructuredLogger.get_logger("fp-mongo-factory")


def create_fp_mongo_client(config: Any, *, component: str) -> Any:
	default_uri = get_config_value(config, "mongodb.default_uri", "mongodb://localhost:27017")
	logger.info("Connecting to MongoDB", component=component)
	return create_mongo_client(default_uri=default_uri)
