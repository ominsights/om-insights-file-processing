"""Vector-store factory for FP worker composition."""

from __future__ import annotations

from typing import Any

from file_processor.bootstrap.config import is_local_environment
from file_processor.storage.mongodb_store import MongoDBVectorStore
from shared_layer.logging import StructuredLogger

logger = StructuredLogger.get_logger("fp-vector-store-factory")


def create_vector_stores(mongo_client: Any, config: Any) -> list[Any]:
	"""Create ordered vector stores.

	List order is a runtime contract: index 0 is the authoritative primary
	retrieval store and index 1+ are secondary/non-fatal dual-write stores.
	"""
	stores: list[Any] = [MongoDBVectorStore(mongo_client=mongo_client, config=config)]
	if not is_local_environment():
		from file_processor.storage.s3_vectors_store import S3VectorsStore

		stores.append(S3VectorsStore(config=config))
		logger.info("Vector stores: MongoDB + S3Vectors", component="WorkerContainer")
	else:
		logger.info("Vector stores: MongoDB only (local mode)", component="WorkerContainer")
	return stores
