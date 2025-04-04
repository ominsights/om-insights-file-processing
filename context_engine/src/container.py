"""
Dependency injection container for the context engine Lambda.
Wires up all retrievers, router, and the main context engine service.
"""

from context_engine.service.context_engine_service import ContextEngineService
from context_engine.router.context_router import ContextRouter
from context_engine.di.retriever_factory import RetrieverFactory  # if still separate

def get_context_engine_service() -> ContextEngineService:
    # You can wire dependencies manually or use a factory if needed
    router = ContextRouter()
    retriever_factory = RetrieverFactory()
    return ContextEngineService(router=router, retriever_factory=retriever_factory)