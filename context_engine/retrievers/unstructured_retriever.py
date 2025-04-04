"""
Retrieves unstructured context from OpenSearch, Pinecone, etc.
"""

from context_engine.retrievers.base import BaseRetriever
from context_engine.models.context_query import ContextQuery
from context_engine.models.context_chunk import ContextChunk
from typing import List

class UnstructuredRetriever(BaseRetriever):
    def retrieve(self, query: ContextQuery) -> List[ContextChunk]:
        # TODO: Perform vector search or keyword match from OpenSearch
        raise NotImplementedError