"""Write-side contract for FP chunk index implementations."""

from typing import Protocol, List, Dict, Any, runtime_checkable


@runtime_checkable
class ChunkIndexProtocol(Protocol):
    """Store, publish, and delete chunk vectors written by File Processing.

    Query-time search belongs to MCP. FP owns only the write-side contract
    needed to make chunks durable, publish them into tenant scope, and remove
    them when processing fails or a document is deleted.
    """

    def store_vectors(
        self,
        vectors: List[Dict[str, Any]],
        index_name: str,
    ) -> None:
        """
        Store vectors with metadata.
        
        Args:
            vectors: List of dicts with 'id', 'vector', 'metadata' keys.
            index_name: Logical index name (e.g., '{business_id}/documents').
            
        Raises:
            VectorStoreError: If storage fails.
        """
        ...

    def delete_vectors(
        self,
        document_id: str,
        index_name: str,
    ) -> int:
        """
        Delete all vectors for a document.
        
        Args:
            document_id: Document ID to delete vectors for.
            index_name: Logical index name.
            
        Returns:
            Number of vectors deleted.
            
        Raises:
            VectorStoreError: If deletion fails.
        """
        ...

    def publish_vectors(
        self,
        document_id: str,
        business_id: str,
        index_name: str,
    ) -> int:
        """Publish staged vectors into the tenant query scope.

        Stores that do not stage chunks may return 0 or implement this as a
        no-op, but the primary Mongo chunk repository must fail closed on count
        mismatches.
        """
        ...
