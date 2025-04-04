"""
ContextRouter determines which retrievers to use based on the query input.
This is the first component invoked by the ContextEngineService.
"""

from context_engine.models.context_query import ContextQuery
from context_engine.retrievers.base import BaseRetriever

class ContextRouter:
    def route(self, query: ContextQuery) -> list[type[BaseRetriever]]:
        """
        Takes in the query metadata and returns a list of retriever classes (not instances).
        These will be instantiated via the retriever factory.
        """
        # TODO: Implement routing logic based on query intent, region, data type, etc.
        # Example:
        # if "sales" in query.query.lower():
        #     return [StructuredRetriever, SummariesRetriever]
        # elif "review" in query.query.lower():
        #     return [UnstructuredRetriever]
        # else:
        #     return [StructuredRetriever]

        raise NotImplementedError("ContextRouter.route() not implemented yet.")