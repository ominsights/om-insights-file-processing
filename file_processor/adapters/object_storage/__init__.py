"""Object storage adapters."""

from file_processor.adapters.object_storage.local import LocalStorageAdapter
from file_processor.adapters.object_storage.s3 import S3Adapter

__all__ = ["LocalStorageAdapter", "S3Adapter"]
