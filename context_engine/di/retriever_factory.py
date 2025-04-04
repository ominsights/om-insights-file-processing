"""
RetrieverFactory is responsible for instantiating the appropriate retriever objects
based on the retriever classes returned by the ContextRouter.
"""

from context_engine.models.context_query import ContextQuery
from context_engine.retrievers.base import BaseRetriever

class RetrieverFactory:
    def build_retrievers(self, retriever_classes: list[type[BaseRetriever]], query: ContextQuery) -> list[BaseRetriever]:
        """
        Given retriever classes and the query, returns initialized retriever instances.

        Args:
            retriever_classes: List of retriever class types (e.g., StructuredRetriever)
            query: The current context query

        Returns:
            List of retriever instances
        """
        retrievers = []

        for retriever_cls in retriever_classes:
            # Optionally inject dependencies here if needed in future
            retrievers.append(retriever_cls())

        return retrievers