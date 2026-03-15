# file_processor/services/vector_store/mongodb_vector_store.py
"""
MongoDB vector store — writes chunk embeddings to document_chunks collection.

This is the Phase 1 primary store. In Phase 3 (cutover to S3 Vectors),
embedding writes here will stop, but text/metadata writes will continue.

Matches Business Service DocumentChunk schema and MCP Server query patterns.
"""
from datetime import datetime
from typing import List, Dict, Any, Optional

from file_processor.core.interfaces import VectorStoreProtocol
from file_processor.exceptions import VectorStoreError
from shared_layer.logging import StructuredLogger

logger = StructuredLogger.get_logger("mongodb-vector-store")


class MongoDBVectorStore(VectorStoreProtocol):
    """
    Stores vectors + chunk text in MongoDB document_chunks collection.
    
    Implements VectorStoreProtocol for the dual-write migration strategy.
    """
    
    def __init__(self, mongo_client: Any, config: Optional[Any] = None):
        """
        Initialize MongoDB vector store.
        
        Args:
            mongo_client: PyMongo client instance
            config: Configuration object (dependency-injector Configuration or dict)
        """
        self._config = config
        db_name = self._get_config_value("mongodb.database", "ominsights")
        self.db = mongo_client.get_database(db_name)
        self.chunks_collection = self.db["document_chunks"]
        
        logger.info(
            "MongoDB vector store initialized",
            component="MongoDBVectorStore",
            database=db_name,
        )
    
    def store_vectors(
        self,
        vectors: List[Dict[str, Any]],
        index_name: str,
    ) -> None:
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
            doc_id = vectors[0]["metadata"].get("document_id")
            if doc_id:
                deleted = self.chunks_collection.delete_many({"document_id": doc_id})
                logger.info(
                    "Cleared existing chunks",
                    component="MongoDBVectorStore",
                    document_id=doc_id,
                    deleted=deleted.deleted_count,
                )
            
            # Build MongoDB documents from vector dicts
            chunk_docs = []
            for v in vectors:
                meta = v["metadata"]
                chunk_docs.append({
                    "_id": v["id"],
                    "document_id": meta.get("document_id"),
                    "user_id": meta.get("user_id"),
                    "business_id": meta.get("business_id"),
                    "chunk_index": meta.get("chunk_index"),
                    "content": meta.get("content"),
                    "content_length": len(meta.get("content", "")),
                    "start_char": meta.get("start_char"),
                    "end_char": meta.get("end_char"),
                    "page_number": meta.get("page_number"),
                    "heading": meta.get("heading"),
                    "embedding": v["vector"],
                    "embedding_model": meta.get("embedding_model"),
                    "document_filename": meta.get("filename"),
                    "document_type": meta.get("document_type"),
                    "vertical": meta.get("vertical"),
                    "created_at": datetime.utcnow(),
                })
            
            self.chunks_collection.insert_many(chunk_docs)
            logger.info(
                "Chunks written to MongoDB",
                component="MongoDBVectorStore",
                document_id=doc_id,
                count=len(chunk_docs),
            )
            
        except Exception as e:
            raise VectorStoreError(
                message=f"Failed to store vectors in MongoDB: {str(e)}",
                store_type="MongoDB",
                operation="store_vectors",
                index_name=index_name,
                cause=e,
            )
    
    def delete_vectors(
        self,
        document_id: str,
        index_name: str,
    ) -> int:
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
            result = self.chunks_collection.delete_many({"document_id": document_id})
            logger.info(
                "Vectors deleted",
                component="MongoDBVectorStore",
                document_id=document_id,
                count=result.deleted_count,
            )
            return result.deleted_count
            
        except Exception as e:
            raise VectorStoreError(
                message=f"Failed to delete vectors from MongoDB: {str(e)}",
                store_type="MongoDB",
                operation="delete_vectors",
                document_id=document_id,
                cause=e,
            )
    
    def query_vectors(
        self,
        query_vector: List[float],
        index_name: str,
        top_k: int = 10,
        filters: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        """
        Query vectors from MongoDB (basic filter, no vector similarity).
        
        Note: Real vector search happens via MCP Server using Atlas Search
        or will be migrated to S3 Vectors. This is a basic filter-only query.
        
        Args:
            query_vector: Query embedding (not used for basic MongoDB)
            index_name: Logical index name (not used for MongoDB)
            top_k: Number of results to return
            filters: Optional metadata filters
            
        Returns:
            List of matching documents
            
        Raises:
            VectorStoreError: If query fails
        """
        try:
            query = filters or {}
            cursor = self.chunks_collection.find(query).limit(top_k)
            
            return [
                {
                    "id": doc["_id"],
                    "score": 1.0,  # No similarity scoring in basic MongoDB
                    "metadata": {
                        k: v for k, v in doc.items()
                        if k not in ("_id", "embedding")
                    },
                }
                for doc in cursor
            ]
            
        except Exception as e:
            raise VectorStoreError(
                message=f"Failed to query vectors from MongoDB: {str(e)}",
                store_type="MongoDB",
                operation="query_vectors",
                index_name=index_name,
                cause=e,
            )
    
    def _get_config_value(self, key_path: str, default: Any = None) -> Any:
        """
        Get a config value using dot notation.
        
        Handles both dict configs and dependency-injector Configuration objects.
        """
        if self._config is None:
            return default
        
        keys = key_path.split(".")
        value = self._config
        
        try:
            for key in keys:
                if hasattr(value, key):
                    value = getattr(value, key)
                elif isinstance(value, dict) and key in value:
                    value = value[key]
                else:
                    return default
            
            # Call if it's a provider/callable
            if callable(value):
                return value()
            return value
            
        except Exception:
            return default