# file_processor/storage/local_storage_adapter.py
"""
Local Storage Adapter — drop-in replacement for S3Adapter in local dev.

Implements the same interface as S3Adapter (get_object, put_object)
but reads/writes to local disk. Used when ENVIRONMENT=local.

The pipeline calls:
  - s3_adapter.get_object(bucket, key) → returns bytes
  - s3_adapter.put_object(bucket, key, body) → writes bytes
  - s3_adapter.s3_client.head_object(Bucket=, Key=) → checks existence (Gate)
"""
import os

from shared_layer.logging import StructuredLogger

logger=StructuredLogger.get_logger("local-storage-adapter")


class _LocalS3ClientShim:
	"""Mimics boto3 s3_client.head_object() for Gate compatibility."""
	
	def __init__(self, base_dir: str):
		self.base_dir=base_dir
	
	def head_object(self, Bucket: str, Key: str):
		path=os.path.join(self.base_dir, Key)
		if not os.path.exists(path):
			raise FileNotFoundError(f"Local file not found: {path}")
		return {"ContentLength": os.path.getsize(path)}


class LocalStorageAdapter:
	"""
	Local filesystem adapter with the same interface as S3Adapter.

	Maps S3 operations to local disk. The 'bucket' param is ignored.
	"""
	
	def __init__(self, base_dir: str, config: dict = None):
		self.base_dir=base_dir
		self.config=config or {}
		self.s3_client=_LocalS3ClientShim(base_dir)
		os.makedirs(base_dir, exist_ok=True)
		logger.info("LocalStorageAdapter initialized", component="LocalStorageAdapter", base_dir=base_dir)
	
	def get_object(self, bucket: str, key: str) -> bytes:
		path=os.path.join(self.base_dir, key)
		if not os.path.exists(path):
			raise FileNotFoundError(f"File not found: {path}")
		with open(path, "rb") as f:
			data=f.read()
		logger.info(f"Read local file: {key}", component="LocalStorageAdapter", size_bytes=len(data))
		return data
	
	def put_object(self, bucket: str, key: str, body: bytes):
		path=os.path.join(self.base_dir, key)
		os.makedirs(os.path.dirname(path), exist_ok=True)
		with open(path, "wb") as f:
			f.write(body)
		logger.info(f"Wrote local file: {key}", component="LocalStorageAdapter", size_bytes=len(body))
		return {"ResponseMetadata": {"HTTPStatusCode": 200}}
	
	def delete_object(self, bucket: str, key: str):
		path=os.path.join(self.base_dir, key)
		if os.path.exists(path):
			os.remove(path)
		return {"ResponseMetadata": {"HTTPStatusCode": 204}}
	
	def list_objects(self, bucket: str, prefix: str = ""):
		base=os.path.join(self.base_dir, prefix)
		if not os.path.exists(base):
			return []
		results=[]
		for root, _, files in os.walk(base):
			for fname in files:
				full=os.path.join(root, fname)
				key=os.path.relpath(full, self.base_dir)
				results.append({"Key": key, "Size": os.path.getsize(full)})
		return results