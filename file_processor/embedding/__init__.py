# file_processor/embedding/__init__.py
"""
Embedding Domain — Generate vector embeddings from text.

Current implementation lives in shared_layer/aws/adapters/bedrock_adapter.py.
This package is a placeholder for future custom embedding adapters.

To add a new embedding adapter:
  1. Create a new file here (e.g. openai_embedder.py)
  2. Implement EmbedderProtocol from core/embedder_protocol.py
  3. Register it in WorkerContainer DI config

Re-exports BedrockEmbeddingAdapter for convenience.
"""

from shared_layer.aws.adapters.bedrock_adapter import BedrockEmbeddingAdapter

__all__=["BedrockEmbeddingAdapter", ]
