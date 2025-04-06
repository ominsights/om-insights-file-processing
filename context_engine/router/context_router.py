"""
ContextRouter determines which retrievers to use based on the query input.
This is the first component invoked by the ContextEngineService.
"""
from typing import Optional, Any
from context_engine.models.context_query import ContextQuery
from context_engine.retrievers.base import BaseRetriever
from context_engine.retrievers.structured_retriever import StructuredRetriever


class ContextRouter:
        """
        Takes in the query metadata and returns a list of retriever classes (not instances).
        These will be instantiated via the retriever factory.
        This is where you:
	•	Load retriever tools (LangChain Tool-wrapped retrievers)
	•	Either call tools directly (tool._run(mcp_context))
	•	Or pass them into a LangChain Agent to let the LLM decide which to run

So yes — router is where you invoke or pass the tools.
        """
        # TODO: Implement routing logic based on query intent, region, data type, etc.
        # Example:
        # if "sales" in query.query.lower():
        #     return [StructuredRetriever, SummariesRetriever]
        # elif "review" in query.query.lower():
        #     return [UnstructuredRetriever]
        # else:
        #     return [StructuredRetriever]
        def route(self, query: ContextQuery) -> list[type[BaseRetriever]]:
            # Basic routing rule to enrich query with data_type
            if "sales" in query.query.lower():
                query.data_type = "sales"
                return [StructuredRetriever]
            elif "inventory" in query.query.lower():
                query.data_type = "inventory"
                return [StructuredRetriever]
            elif "marketing" in query.query.lower():
                query.data_type = "marketing"
                return [StructuredRetriever]

            # Default fallback
            query.data_type = "general"
            return []