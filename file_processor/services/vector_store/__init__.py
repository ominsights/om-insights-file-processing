# file_processor/services/vector_store/__init__.py
"""Vector store abstraction layer for embedding storage backends."""
from file_processor.services.vector_store.vector_store_interface import VectorStoreInterface

__all__=["VectorStoreInterface"]