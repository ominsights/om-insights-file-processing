"""Contract for Lambda services that process one SQS record."""

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class RecordProcessorProtocol(Protocol):
	"""Process one SQS record and return a handler-readable result."""

	def process_record(self, record: dict[str, Any]) -> dict[str, Any]: ...
