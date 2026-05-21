"""Protocol for embedding generation implementations."""

from typing import Protocol, List, runtime_checkable


@runtime_checkable
class EmbedderProtocol(Protocol):
	"""Generate embedding vectors from text chunks.

	Implementations: OpenAIEmbedder, BedrockEmbeddingAdapter.
	"""
	
	def embed_batch(self, texts: List[str]) -> List[List[float]]: ...
