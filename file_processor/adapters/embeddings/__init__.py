"""Embedding provider adapters."""

from file_processor.adapters.embeddings.bedrock import BedrockEmbeddingAdapter
from file_processor.adapters.embeddings.openai import OpenAIEmbedder

__all__ = ["BedrockEmbeddingAdapter", "OpenAIEmbedder"]
