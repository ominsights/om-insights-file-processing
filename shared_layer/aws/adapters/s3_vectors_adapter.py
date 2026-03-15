# shared_layer/aws/adapters/s3_vectors_adapter.py
"""
S3 Vectors adapter — low-level AWS SDK wrapper for S3 Vectors operations.

This adapter follows the same pattern as s3_adapter.py and bedrock_adapter.py:
  - Wraps boto3/SDK calls with structured logging and error handling
  - Config-driven (bucket, region from document_worker_config.yaml)
  - Used by S3VectorsStore (in file_processor/services/vector_store/)

S3 Vectors SDK is in preview (March 2026). This adapter provides the SDK
interface that S3VectorsStore delegates to. When the SDK is GA, only this
file needs updating — all callers remain unchanged.

Per Lesson 2: shared_layer is used by ALL OmInsights services. This adapter
is generic enough for File Processor, MCP Server, and Context Engine to use.
"""
from typing import List, Dict, Any, Optional

from shared_layer.logging import StructuredLogger

logger=StructuredLogger.get_logger("s3-vectors-adapter")


class S3VectorsAdapter:
	"""Low-level adapter for S3 Vectors operations.

	Wraps the S3 Vectors SDK with consistent error handling and logging.
	When SDK is not available, operations are no-ops that log at debug level.
	"""
	
	def __init__(self, config: Optional[dict] = None):
		"""
		Args:
			config: Configuration dict with s3_vectors.bucket, s3_vectors.region, etc.
		"""
		self.config=config or {}
		self.bucket=self._cfg("s3_vectors.bucket", "ominsights-vectors")
		self.region=self._cfg("s3_vectors.region", "us-east-1")
		self.index_prefix=self._cfg("s3_vectors.index_prefix", "indexes")
		self.enabled=bool(self._cfg("s3_vectors.enabled", False))
		
		self._client=None
		if self.enabled:
			self._client=self._create_client()
	
	def _create_client(self):
		"""Create S3 Vectors SDK client.

		Returns None if SDK is not yet available (preview).
		"""
		try:
			# TODO: Replace with actual S3 Vectors SDK import when GA
			# import boto3
			# return boto3.client('s3vectors', region_name=self.region)
			logger.info("S3 Vectors client initialized (stub)", component="S3VectorsAdapter", bucket=self.bucket,
						region=self.region)
			return None  # Stub until SDK GA
		except Exception as e:
			logger.warning("S3 Vectors SDK not available", component="S3VectorsAdapter", error=str(e))
			return None
	
	# ── Vector Operations ───────────────────────────────────────────────────
	
	def put_vectors(self, index_name: str, vectors: List[Dict[str, Any]], ) -> Dict[str, Any]:
		"""Store vectors in an S3 Vectors index.

		Args:
			index_name: Index name (e.g., '{business_id}/documents').
			vectors: List of dicts with 'id', 'vector', 'metadata' keys.

		Returns:
			Response dict with status info.
		"""
		full_index=f"{self.index_prefix}/{index_name}"
		
		if not self._client:
			logger.debug("S3 Vectors put_vectors (stub)", component="S3VectorsAdapter", index_name=full_index,
						 count=len(vectors))
			return {"status": "stub", "count": len(vectors)}
		
		try:
			# TODO: Actual SDK call when GA
			# response = self._client.put_vectors(
			#     bucketName=self.bucket,
			#     indexName=full_index,
			#     vectors=[{
			#         "key": v["id"],
			#         "data": {"float32": v["vector"]},
			#         "metadata": v.get("metadata", {}),
			#     } for v in vectors]
			# )
			logger.info("Vectors stored in S3 Vectors", component="S3VectorsAdapter", index_name=full_index,
						count=len(vectors))
			return {"status": "stub", "count": len(vectors)}
		
		except Exception as e:
			logger.error("Failed to store vectors in S3 Vectors", component="S3VectorsAdapter", index_name=full_index,
						 error=str(e))
			raise
	
	def query_vectors(self, index_name: str, query_vector: List[float], top_k: int = 10,
			filters: Optional[Dict[str, Any]] = None, ) -> List[Dict[str, Any]]:
		"""Query similar vectors from an S3 Vectors index.

		Args:
			index_name: Index name.
			query_vector: Query embedding.
			top_k: Number of results.
			filters: Optional metadata filters.

		Returns:
			List of dicts with 'id', 'score', 'metadata'.
		"""
		full_index=f"{self.index_prefix}/{index_name}"
		
		if not self._client:
			logger.debug("S3 Vectors query_vectors (stub)", component="S3VectorsAdapter", index_name=full_index,
						 top_k=top_k)
			return []
		
		try:
			# TODO: Actual SDK call when GA
			# response = self._client.query_vectors(
			#     bucketName=self.bucket,
			#     indexName=full_index,
			#     queryVector={"float32": query_vector},
			#     topK=top_k,
			#     filter=filters,
			# )
			# return [{
			#     "id": r["key"],
			#     "score": r["score"],
			#     "metadata": r.get("metadata", {}),
			# } for r in response.get("vectors", [])]
			return []
		
		except Exception as e:
			logger.error("Failed to query vectors from S3 Vectors", component="S3VectorsAdapter", index_name=full_index,
						 error=str(e))
			raise
	
	def delete_vectors(self, index_name: str, vector_ids: Optional[List[str]] = None, filter_key: Optional[str] = None,
			filter_value: Optional[str] = None, ) -> int:
		"""Delete vectors from an S3 Vectors index.

		Can delete by specific IDs or by a metadata filter (e.g., document_id).

		Args:
			index_name: Index name.
			vector_ids: Specific vector IDs to delete.
			filter_key: Metadata key to filter by (e.g., 'document_id').
			filter_value: Metadata value to match.

		Returns:
			Number of vectors deleted.
		"""
		full_index=f"{self.index_prefix}/{index_name}"
		
		if not self._client:
			logger.debug("S3 Vectors delete_vectors (stub)", component="S3VectorsAdapter", index_name=full_index,
						 ids_count=len(vector_ids) if vector_ids else 0)
			return 0
		
		try:
			# TODO: Actual SDK call when GA
			# if vector_ids:
			#     response = self._client.delete_vectors(
			#         bucketName=self.bucket,
			#         indexName=full_index,
			#         keys=vector_ids,
			#     )
			# elif filter_key and filter_value:
			#     response = self._client.delete_vectors(
			#         bucketName=self.bucket,
			#         indexName=full_index,
			#         filter={filter_key: {"$eq": filter_value}},
			#     )
			logger.info("Vectors deleted from S3 Vectors", component="S3VectorsAdapter", index_name=full_index)
			return 0
		
		except Exception as e:
			logger.error("Failed to delete vectors from S3 Vectors", component="S3VectorsAdapter",
						 index_name=full_index, error=str(e))
			raise
	
	def create_index(self, index_name: str, dimensions: int = 1024, distance_metric: str = "cosine", ) -> Dict[
		str, Any]:
		"""Create a new vector index in S3 Vectors.

		Called once per business during onboarding (idempotent).

		Args:
			index_name: Index name (e.g., '{business_id}/documents').
			dimensions: Vector dimensions (1024 for Titan v2).
			distance_metric: 'cosine', 'euclidean', or 'dotproduct'.

		Returns:
			Response dict with index info.
		"""
		full_index=f"{self.index_prefix}/{index_name}"
		
		if not self._client:
			logger.debug("S3 Vectors create_index (stub)", component="S3VectorsAdapter", index_name=full_index,
						 dimensions=dimensions)
			return {"status": "stub", "index_name": full_index}
		
		try:
			# TODO: Actual SDK call when GA
			# response = self._client.create_index(
			#     bucketName=self.bucket,
			#     indexName=full_index,
			#     dimensions=dimensions,
			#     distanceMetric=distance_metric,
			# )
			logger.info("Index created in S3 Vectors", component="S3VectorsAdapter", index_name=full_index,
						dimensions=dimensions)
			return {"status": "stub", "index_name": full_index}
		
		except Exception as e:
			logger.error("Failed to create index in S3 Vectors", component="S3VectorsAdapter", index_name=full_index,
						 error=str(e))
			raise
	
	# ── Config Helper ───────────────────────────────────────────────────────
	
	def _cfg(self, dotted_key: str, default=None):
		"""Read a dotted key from config."""
		keys=dotted_key.split(".")
		value=self.config
		for key in keys:
			if isinstance(value, dict):
				value=value.get(key)
			else:
				return default
			if value is None:
				return default
		return value