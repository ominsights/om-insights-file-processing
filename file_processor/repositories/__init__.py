"""Persistence repositories for File Processing."""

from file_processor.repositories.document_status import DocumentStatusRepository
from file_processor.repositories.mongo_chunk_index import MongoChunkIndexRepository

__all__ = ["DocumentStatusRepository", "MongoChunkIndexRepository"]
