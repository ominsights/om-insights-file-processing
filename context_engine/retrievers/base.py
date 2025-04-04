"""
BaseRetriever defines the common interface for all retrievers.
"""

from abc import ABC, abstractmethod
from context_engine.models.context_query import ContextQuery
from context_engine.models.context_chunk import ContextChunk
from typing import List

class BaseRetriever(ABC):
    @abstractmethod
    def retrieve(self, query: ContextQuery) -> List[ContextChunk]:
        """
        Perform retrieval based on the query.
        Returns a list of standardized context chunks.
        """
        pass