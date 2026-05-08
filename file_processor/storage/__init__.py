# file_processor/storage/__init__.py
"""
Storage Domain - Vector stores for RAG.

This module contains vector storage implementations:
- MongoDBVectorStore: Primary store (Phase 1-3)
- S3VectorsStore: File Processing S3 Vectors adapter (cost-optimized, Phase 3+)
"""
from file_processor.storage.mongodb_store import MongoDBVectorStore

__all__=["MongoDBVectorStore", ]
