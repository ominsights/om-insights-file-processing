# file_processor/processing/openai_embedder.py
"""
OpenAI Embeddings adapter — local dev alternative to Bedrock Titan.

Used when ENVIRONMENT=local (no AWS credentials needed).
Prod uses BedrockEmbeddingAdapter via WorkerContainer.

Implements EmbedderProtocol so it's a drop-in replacement.
"""
import os
from typing import List

from file_processor.core.embedder_protocol import EmbedderProtocol
from shared_layer.logging import StructuredLogger

logger=StructuredLogger.get_logger("openai-embedder")


class OpenAIEmbedder(EmbedderProtocol):
	"""OpenAI text-embedding-3-small for local development.

	Dimensions: 1536 (default) — close enough to Titan's 1024 for dev.
	Cost: ~$0.02 per 1M tokens (negligible for dev).
	"""
	
	def __init__(self, api_key: str = None, model: str = "text-embedding-3-small"):
		self.api_key=api_key or os.environ.get("OPENAI_API_KEY", "")
		self.model=model
		if not self.api_key:
			raise ValueError("OPENAI_API_KEY is required for OpenAIEmbedder")
	
	def embed_batch(self, texts: List[str]) -> List[List[float]]:
		"""Generate embeddings for a batch of texts."""
		import openai
		
		client=openai.OpenAI(api_key=self.api_key)
		
		# OpenAI supports batch embedding natively
		response=client.embeddings.create(model=self.model, input=texts, )
		
		embeddings=[item.embedding for item in response.data]
		
		logger.info("OpenAI embeddings generated", component="OpenAIEmbedder", count=len(embeddings),
			dimensions=len(embeddings[0]) if embeddings else 0, model=self.model, )
		return embeddings