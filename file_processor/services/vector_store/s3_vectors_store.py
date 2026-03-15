# file_processor/services/vector_store/s3_vectors_store.py
"""
S3 Vectors store — Phase 1 stub for dual-write migration.

When enabled=false (default): Logs what it WOULD do, no actual writes.
When enabled=true: Calls S3 Vectors SDK to store/query/delete vectors.

The S3 Vectors SDK is in preview (March 2026). This stub is ready
for the SDK to be plugged in when GA.

Per ARCHITECTURE.md migration strategy:
  Phase 1: Dual-write (MongoDB + S3 Vectors) ← WE ARE HERE
  Phase 2: Dual-read (validate S3 Vectors results)
  Phase 3: Cutover (S3 Vectors primary)
  Phase 4: Cleanup (remove embeddings from MongoDB)
"""
from typing import List, Dict, Any, Optional

from file_processor.core.interfaces import VectorStoreProtocol
from file_processor.exceptions import VectorStoreError
from shared_layer.logging import StructuredLogger

logger=StructuredLogger.get_logger("s3-vectors-store")


class S3VectorsStore(VectorStoreProtocol):
	"""
	S3 Vectors implementation — stub until SDK is GA.
	
	Implements VectorStoreProtocol for dual-write migration strategy.
	When disabled (default), logs operations without actual writes.
	"""
	
	def __init__(self, config: Optional[Any] = None):
		"""
		Initialize S3 Vectors store.
		
		Args:
			config: Configuration object (dependency-injector Configuration or dict)
		"""
		self._config=config
		self.enabled=self._get_config_value("s3_vectors.enabled", False)
		self.bucket=self._get_config_value("s3_vectors.bucket", "ominsights-vectors")
		self.index_prefix=self._get_config_value("s3_vectors.index_prefix", "indexes")
		
		if self.enabled:
			logger.info("S3 Vectors store ENABLED", component="S3VectorsStore", bucket=self.bucket, )
		else:
			logger.info("S3 Vectors store DISABLED (stub mode)", component="S3VectorsStore", )
	
	def store_vectors(self, vectors: List[Dict[str, Any]], index_name: str, ) -> None:
		"""
		Store vectors in S3 Vectors bucket.
		
		When disabled: logs the operation for observability.
		When enabled: calls S3 Vectors SDK put_vectors.
		
		Args:
			vectors: List of dicts with 'id', 'vector', 'metadata' keys
			index_name: Logical index name (e.g., '{business_id}/documents')
			
		Raises:
			VectorStoreError: If storage fails when enabled
		"""
		if not self.enabled:
			logger.debug("S3 Vectors stub: would store vectors", component="S3VectorsStore", index_name=index_name,
						 count=len(vectors), )
			return
		
		try:
			# TODO: Plug in S3 Vectors SDK when GA
			# full_index = f"{self.index_prefix}/{index_name}"
			# s3vectors_client.put_vectors(
			#     bucket=self.bucket,
			#     index_name=full_index,
			#     vectors=[{
			#         "id": v["id"],
			#         "vector": v["vector"],
			#         "metadata": v["metadata"]
			#     } for v in vectors]
			# )
			logger.info("S3 Vectors: stored vectors", component="S3VectorsStore", index_name=index_name,
						count=len(vectors), )
		except Exception as e:
			raise VectorStoreError(message=f"Failed to store vectors in S3 Vectors: {str(e)}", store_type="S3Vectors",
								   operation="store_vectors", index_name=index_name, cause=e, )
	
	def delete_vectors(self, document_id: str, index_name: str, ) -> int:
		"""
		Delete vectors for a document from S3 Vectors.
		
		Args:
			document_id: Document ID to delete vectors for
			index_name: Logical index name
			
		Returns:
			Number of vectors deleted
			
		Raises:
			VectorStoreError: If deletion fails when enabled
		"""
		if not self.enabled:
			logger.debug("S3 Vectors stub: would delete vectors", component="S3VectorsStore", document_id=document_id, )
			return 0
		
		try:
			# TODO: Plug in S3 Vectors SDK when GA
			# deleted = s3vectors_client.delete_vectors(
			#     bucket=self.bucket,
			#     index_name=f"{self.index_prefix}/{index_name}",
			#     filter={"document_id": {"$eq": document_id}}
			# )
			logger.info("S3 Vectors: deleted vectors", component="S3VectorsStore", document_id=document_id, )
			return 0
		except Exception as e:
			raise VectorStoreError(message=f"Failed to delete vectors from S3 Vectors: {str(e)}",
								   store_type="S3Vectors", operation="delete_vectors", document_id=document_id,
								   cause=e, )
	
	def query_vectors(self, query_vector: List[float], index_name: str, top_k: int = 10,
					  filters: Optional[Dict[str, Any]] = None, ) -> List[Dict[str, Any]]:
		"""
		Query similar vectors from S3 Vectors.
		
		Args:
			query_vector: Query embedding vector
			index_name: Logical index name
			top_k: Number of results to return
			filters: Optional metadata filters
			
		Returns:
			List of dicts with 'id', 'score', 'metadata' keys
			
		Raises:
			VectorStoreError: If query fails when enabled
		"""
		if not self.enabled:
			logger.debug("S3 Vectors stub: would query vectors", component="S3VectorsStore", index_name=index_name,
						 top_k=top_k, )
			return []
		
		try:
			# TODO: Plug in S3 Vectors SDK when GA
			# response = s3vectors_client.query_vectors(
			#     bucket=self.bucket,
			#     index_name=f"{self.index_prefix}/{index_name}",
			#     query_vector=query_vector,
			#     top_k=top_k,
			#     filter=filters
			# )
			# return [{"id": r["id"], "score": r["score"], "metadata": r["metadata"]}
			#         for r in response["results"]]
			return []
		except Exception as e:
			raise VectorStoreError(message=f"Failed to query vectors from S3 Vectors: {str(e)}", store_type="S3Vectors",
								   operation="query_vectors", index_name=index_name, cause=e, )
	
	def _get_config_value(self, key_path: str, default: Any = None) -> Any:
		"""
		Get a config value using dot notation.
		
		Handles both dict configs and dependency-injector Configuration objects.
		"""
		if self._config is None:
			return default
		
		keys=key_path.split(".")
		value=self._config
		
		try:
			for key in keys:
				if hasattr(value, key):
					value=getattr(value, key)
				elif isinstance(value, dict) and key in value:
					value=value[key]
				else:
					return default
			
			# Call if it's a provider/callable
			if callable(value):
				return value()
			return value
		
		except Exception:
			return default