"""
BaseRetriever defines the common interface for all retrievers.
"""

from abc import ABC, abstractmethod
from context_engine.models.context_query import ContextQuery
from context_engine.models.context_chunk import ContextChunk
from typing import List, Optional

from context_engine.models.mcp_context import MCPContext


class BaseRetriever(ABC):
    @abstractmethod
    def retrieve(self, query: ContextQuery) -> List[ContextChunk]:
        """
        Perform retrieval based on the query.
        Returns a list of standardized context chunks.
        """
        pass

    def load_session_context(self, session_id: str) -> Optional[MCPContext]:
        """
        Load context from a specific session ID.
        Returns an optional MCPContext object.
        """
        pass

    def save_context(self, context: MCPContext) -> None:
        """
        Save context to a specific session ID.
        """
        pass