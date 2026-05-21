"""Chunk-index factory for FP worker composition."""

from __future__ import annotations

from typing import Any

from file_processor.bootstrap.config import is_local_environment
from file_processor.repositories.mongo_chunk_index import MongoChunkIndexRepository
from shared_layer.logging import StructuredLogger

logger = StructuredLogger.get_logger("fp-chunk-index-factory")


def create_chunk_indexes(mongo_client: Any, config: Any) -> list[Any]:
	"""Create ordered chunk indexes.

	List order is a runtime contract: index 0 is the authoritative primary
	retrieval store and index 1+ are secondary/non-fatal dual-write stores.
	"""
	stores: list[Any] = [MongoChunkIndexRepository(mongo_client=mongo_client, config=config)]
	if not is_local_environment():
		from file_processor.adapters.vector_indexes.s3_vectors import S3VectorsStore

		stores.append(S3VectorsStore(config=config))
		logger.info("Chunk indexes: MongoDB + S3Vectors", component="WorkerContainer")
	else:
		logger.info("Chunk indexes: MongoDB only (local mode)", component="WorkerContainer")
	return stores
