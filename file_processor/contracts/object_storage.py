"""Object-storage contract used by the FP pipeline and gate."""

from typing import Protocol, runtime_checkable


@runtime_checkable
class ObjectStorageProtocol(Protocol):
	"""Read and write raw/processed document artifacts."""

	def get_object(self, bucket: str, key: str) -> bytes: ...

	def put_object(self, bucket: str, key: str, body: bytes): ...

	def delete_object(self, bucket: str, key: str): ...

	def list_objects(self, bucket: str, prefix: str = "") -> list: ...
