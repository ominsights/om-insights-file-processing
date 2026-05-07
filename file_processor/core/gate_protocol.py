# file_processor/core/gate_protocol.py
"""Protocol for request validation gate."""

from typing import Protocol, runtime_checkable

from file_processor.models.document import DocumentProcessingMessage, GateResult


@runtime_checkable
class GateProtocol(Protocol):
	"""Validate document processing requests.

	Checks: duplicates, storage limits, S3 existence, rate limiting.
	Returns GateResult with action: process / skip / reject / requeue.
	Implementations: DocumentGate.
	"""
	
	def validate_and_route(self, message: DocumentProcessingMessage, mark_processing: bool = True) -> GateResult: ...
