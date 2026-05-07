# file_processor/processing/openai_embedder.py
"""
OpenAI Embeddings adapter.

Used whenever EMBEDDING_PROVIDER resolves to "openai".
Current production config uses text-embedding-3-small.

Implements EmbedderProtocol so it's a drop-in replacement.
"""
import os
from typing import List

from file_processor.core.embedder_protocol import EmbedderProtocol
from shared_layer.logging import StructuredLogger

logger=StructuredLogger.get_logger("openai-embedder")


class OpenAIEmbedder(EmbedderProtocol):
	"""OpenAI text embeddings adapter.

	Default model: text-embedding-3-small.
	Default dimensions: 1536.
	"""
	
	def __init__(self, api_key: str = None, model: str = "text-embedding-3-small", timeout_seconds: float = 60.0):
		self.api_key=api_key or os.environ.get("OPENAI_API_KEY", "")
		self.model=model
		self.timeout_seconds=timeout_seconds
		if not self.api_key:
			raise ValueError("OPENAI_API_KEY is required for OpenAIEmbedder")
	
	def embed_batch(self, texts: List[str]) -> List[List[float]]:
		"""Generate embeddings for a batch of texts."""
		import openai
		
		client=openai.OpenAI(api_key=self.api_key, timeout=self.timeout_seconds)
		
		# OpenAI supports batch embedding natively
		response=client.embeddings.create(model=self.model, input=texts, )
		
		embeddings=[item.embedding for item in response.data]
		
		logger.info("OpenAI embeddings generated", component="OpenAIEmbedder", count=len(embeddings),
			dimensions=len(embeddings[0]) if embeddings else 0, model=self.model, )
		return embeddings
