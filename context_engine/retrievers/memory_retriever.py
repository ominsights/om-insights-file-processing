"""
Retrieves recent conversation or user memory context.
"""

from context_engine.retrievers.base import BaseRetriever
from context_engine.models.context_query import ContextQuery
from context_engine.models.context_chunk import ContextChunk
from typing import List

class MemoryRetriever(BaseRetriever):
    def retrieve(self, query: ContextQuery) -> List[ContextChunk]:
        # TODO: Load from conversation memory store (e.g., Redis, DynamoDB)
        raise NotImplementedError