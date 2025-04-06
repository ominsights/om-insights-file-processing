"""
RetrieverFactory is responsible for instantiating the appropriate retriever objects
based on the retriever classes returned by the ContextRouter.
"""

from context_engine.models.context_query import ContextQuery
from context_engine.retrievers.base import BaseRetriever
from context_engine.retrievers.structured_retriever import StructuredRetriever
from shared_layer.aws.adapters.dynamodb_adapter import DynamoDBAdapter

class RetrieverFactory:
    def __init__(self, dynamodb_adapter, table_mapping):
        self.dynamodb_adapter = dynamodb_adapter
        self.table_mapping = table_mapping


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
        for cls in retriever_classes:
            if cls == StructuredRetriever:
                retrievers.append(
                    StructuredRetriever(
                        db_adapter=self.dynamodb_adapter,
                        table_mapping=self.table_mapping
                    )
                )
            else:
                retrievers.append(cls())
        return retrievers