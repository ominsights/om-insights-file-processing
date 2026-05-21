"""Object-storage adapter factory for FP worker composition."""

from __future__ import annotations

import os
from typing import Any

from file_processor.bootstrap.config import is_local_environment
from shared_layer.logging import StructuredLogger

logger = StructuredLogger.get_logger("fp-object-storage-factory")


def create_object_storage_adapter(config: Any, *, aws_clients: Any | None = None) -> Any:
	if is_local_environment():
		from file_processor.adapters.object_storage.local import LocalStorageAdapter

		base_dir = os.environ.get("LOCAL_UPLOAD_DIR", "../om-insights-business-service/uploads/documents")
		logger.info("Using LocalStorageAdapter", component="WorkerContainer", base_dir=base_dir)
		return LocalStorageAdapter(base_dir=base_dir, config=config)

	from file_processor.adapters.object_storage.s3 import S3Adapter

	resolved_clients = aws_clients() if callable(aws_clients) else aws_clients
	s3_client = resolved_clients.s3_client if resolved_clients is not None else None
	logger.info("Using S3Adapter", component="WorkerContainer")
	return S3Adapter(config=config, s3_client=s3_client)
