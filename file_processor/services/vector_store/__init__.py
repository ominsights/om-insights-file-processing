# file_processor/services/vector_store/__init__.py
"""Vector store implementations for embedding storage backends."""
from file_processor.services.vector_store.mongodb_vector_store import MongoDBVectorStore

# VectorStoreProtocol and S3VectorsStore are in shared_layer
# from shared_layer.repository import VectorStoreProtocol
# from shared_layer.aws.adapters import S3VectorsStore

__all__ = ["MongoDBVectorStore"]