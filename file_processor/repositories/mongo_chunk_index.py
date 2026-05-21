"""MongoDB chunk-index repository.

Owns document_chunks persistence semantics: idempotent replacement, staging,
publishing into tenant scope, and deletion.
"""
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional

from file_processor.exceptions import VectorStoreError
from file_processor.contracts.chunk_index import ChunkIndexProtocol
from shared_layer.logging import StructuredLogger

logger=StructuredLogger.get_logger("mongo-chunk-index")


class MongoChunkIndexRepository(ChunkIndexProtocol):
	"""Stores chunk text and embeddings in MongoDB document_chunks."""
	
	def __init__(self, mongo_client: Any, config: Optional[Any] = None):
		"""
		Initialize MongoDB chunk index.

		Args:
			mongo_client: PyMongo client instance
			config: Configuration object (dependency-injector Configuration or dict)
		"""
		self._config=config
		db_name=self._get_config_value("mongodb.database", "ominsights")
		self.insert_batch_size=max(1, int(self._get_config_value("mongodb.chunk_insert_batch_size", 100)))
		self.db=mongo_client.get_database(db_name)
		self.chunks_collection=self.db["document_chunks"]
		
		logger.info("MongoDB chunk index initialized", component="MongoChunkIndexRepository", database=db_name, )
	
	def store_vectors(self, vectors: List[Dict[str, Any]], index_name: str) -> None:
		"""
		Write chunk documents with embeddings to MongoDB.

		Each vector dict must include:
		  - id: chunk ID
		  - vector: embedding list
		  - metadata: dict with document_id, content, business_id, etc.

		Args:
			vectors: List of vector documents
			index_name: Logical index name (not used for MongoDB)

		Raises:
			VectorStoreError: If storage fails
		"""
		if not vectors:
			return
		
		try:
			# Extract document_id for idempotent re-processing
			doc_id=vectors[0]["metadata"].get("document_id")
			if doc_id:
				deleted=self.chunks_collection.delete_many({"document_id": doc_id})
				logger.info("Cleared existing chunks", component="MongoChunkIndexRepository", document_id=doc_id,
							deleted=deleted.deleted_count, )
			
			# Build MongoDB documents from vector dicts. New chunks are staged
			# under a non-queryable business_id first so MCP cannot retrieve
			# partial chunks while the parent document is still uploaded/processing.
			chunk_docs=[]
			for v in vectors:
				meta=v["metadata"]
				business_id=meta.get("business_id")
				chunk_docs.append(
					{"_id": v["id"], "document_id": meta.get("document_id"), "user_id": meta.get("user_id"),
					 "business_id": self._staging_business_id(business_id),
					 "target_business_id": business_id,
					 "searchable": False,
					 "chunk_index": meta.get("chunk_index"),
					 "content": meta.get("content"), "content_length": len(meta.get("content", "")),
					 "start_char": meta.get("start_char"), "end_char": meta.get("end_char"),
					 "page_number": meta.get("page_number"), "heading": meta.get("heading"), "embedding": v["vector"],
					 "embedding_provider": meta.get("embedding_provider"), "embedding_model": meta.get("embedding_model"),
					 "embedding_dimensions": meta.get("embedding_dimensions"), "document_filename": meta.get("filename"),
					 "document_type": meta.get("document_type"), "vertical": meta.get("vertical"),
					 "created_at": datetime.now(timezone.utc), })
			
			for start in range(0, len(chunk_docs), self.insert_batch_size):
				self.chunks_collection.insert_many(chunk_docs[start:start + self.insert_batch_size], ordered=False)
			logger.info("Chunks written to MongoDB", component="MongoChunkIndexRepository", document_id=doc_id,
						count=len(chunk_docs), insert_batch_size=self.insert_batch_size, searchable=False, )
		
		except Exception as e:
			raise VectorStoreError(message=f"Failed to store vectors in MongoDB: {str(e)}", store_type="MongoDB",
								   operation="store_vectors", index_name=index_name, cause=e, )

	def publish_vectors(self, document_id: str, business_id: str, index_name: str) -> int:
		"""Make staged chunks queryable after processing artifacts are durable.

		MCP searches are scoped by business_id. Keeping staged chunks under a
		non-queryable business_id prevents partial results from leaking during
		long MongoDB writes; this publish step moves them into the tenant scope.
		"""
		try:
			result=self.chunks_collection.update_many(
				{"document_id": document_id, "target_business_id": business_id},
				{"$set": {
					"business_id": business_id,
					"searchable": True,
					"published_at": datetime.now(timezone.utc),
				}, "$unset": {"target_business_id": ""}},
			)
			logger.info("Chunks published to MongoDB", component="MongoChunkIndexRepository",
						document_id=document_id, business_id=business_id, count=result.modified_count)
			return result.modified_count
		except Exception as e:
			raise VectorStoreError(message=f"Failed to publish vectors in MongoDB: {str(e)}", store_type="MongoDB",
								   operation="publish_vectors", index_name=index_name, document_id=document_id,
								   cause=e, )
	
	def delete_vectors(self, document_id: str, index_name: str) -> int:
		"""
		Delete all chunks for a document.

		Args:
			document_id: Document ID to delete vectors for
			index_name: Logical index name (not used for MongoDB)

		Returns:
			Number of vectors deleted

		Raises:
			VectorStoreError: If deletion fails
		"""
		try:
			result=self.chunks_collection.delete_many({"document_id": document_id})
			logger.info("Vectors deleted", component="MongoChunkIndexRepository", document_id=document_id,
						count=result.deleted_count, )
			return result.deleted_count
		
		except Exception as e:
			raise VectorStoreError(message=f"Failed to delete vectors from MongoDB: {str(e)}", store_type="MongoDB",
								   operation="delete_vectors", document_id=document_id, cause=e, )
	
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

	@staticmethod
	def _staging_business_id(business_id: Any) -> str:
		return f"__indexing__:{business_id or 'unknown'}"
