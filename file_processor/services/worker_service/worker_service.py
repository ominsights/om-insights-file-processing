# file_processor/services/worker_service/worker_service.py
"""Abstract base class for document processing workers."""

from abc import ABC, abstractmethod
from typing import Dict


class WorkerService(ABC):
	"""Abstract base class for processing documents."""
	
	@abstractmethod
	def process_data(self, event: dict) -> Dict:
		"""
		Process a document from a validated SQS message.
		Args:
			event: Processing message (DocumentProcessingMessage or dict).
		Returns:
			Dict: Processing result with status and metadata.
		"""
		pass