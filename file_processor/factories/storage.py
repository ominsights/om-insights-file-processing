"""Storage adapter factory for FP worker composition."""

from __future__ import annotations

import os
from typing import Any

from file_processor.bootstrap.config import is_local_environment
from shared_layer.logging import StructuredLogger

logger = StructuredLogger.get_logger("fp-storage-factory")


def create_storage_adapter(config: Any) -> Any:
	if is_local_environment():
		from file_processor.storage.local_storage_adapter import LocalStorageAdapter

		base_dir = os.environ.get("LOCAL_UPLOAD_DIR", "../om-insights-business-service/uploads/documents")
		logger.info("Using LocalStorageAdapter", component="WorkerContainer", base_dir=base_dir)
		return LocalStorageAdapter(base_dir=base_dir, config=config)

	from file_processor.storage.s3_adapter import S3Adapter

	logger.info("Using S3Adapter", component="WorkerContainer")
	return S3Adapter(config=config)
