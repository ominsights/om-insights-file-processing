# file_processor/services/vector_store/vector_store_interface.py
"""
Abstract interface for vector storage backends.

Follows Lesson 3 (Context Engine pattern — interfaces.py for protocols).
Sync interface to match existing pipeline (Lambda processes one doc at a time).

Implementations:
  - MongoDBVectorStore: Current behavior, writes embeddings to document_chunks
  - S3VectorsStore: Phase 1 stub, Phase 2+ real S3 Vectors SDK calls
"""
from abc import ABC, abstractmethod
from typing import List, Dict, Any, Optional


class VectorStoreInterface(ABC):
	"""Abstract interface for vector storage backends.

	Each implementation handles storing/querying/deleting vectors
	for a specific backend (MongoDB, S3 Vectors, etc).
	"""
	
	@abstractmethod
	def store_vectors(self, vectors: List[Dict[str, Any]], index_name: str, ) -> None:
		"""Store vectors with metadata.

		Args:
			vectors: List of dicts with 'id', 'vector', 'metadata' keys.
			index_name: Logical index name (e.g., '{business_id}/documents').
		"""
		pass
	
	@abstractmethod
	def delete_vectors(self, document_id: str, index_name: str, ) -> int:
		"""Delete all vectors for a document.

		Args:
			document_id: Document ID to delete vectors for.
			index_name: Logical index name.

		Returns:
			Number of vectors deleted.
		"""
		pass
	
	@abstractmethod
	def query_vectors(self, query_vector: List[float], index_name: str, top_k: int = 10,
			filters: Optional[Dict[str, Any]] = None, ) -> List[Dict[str, Any]]:
		"""Query similar vectors.

		Args:
			query_vector: Query embedding vector.
			index_name: Logical index name.
			top_k: Number of results to return.
			filters: Optional metadata filters (e.g., {'business_id': 'biz_001'}).

		Returns:
			List of dicts with 'id', 'score', 'metadata' keys.
		"""
		pass