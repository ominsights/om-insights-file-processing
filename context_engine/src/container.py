"""
Dependency injection container for the Context Engine Lambda.
Wires up all retrievers, router, adapters, and the main ContextEngineService.
"""

import os
from dependency_injector import containers, providers

from context_engine.retrievers.session_memory_retriever import SessionMemoryStore
from context_engine.retrievers.structured_retriever import StructuredRetriever
from context_engine.retrievers.unstructured_retriever import UnstructuredRetriever
from context_engine.router.context_router import ContextRouter
from context_engine.di.retriever_factory import RetrieverFactory
from context_engine.service.context_engine_service import ContextEngineService
from shared_layer.aws.adapters.dynamodb_adapter import DynamoDBAdapter
from shared_layer.core_container import CoreContainer
from shared_layer.logging.logger import Logger

logger = Logger()




class ContextEngineContainer(CoreContainer):
    """Context Engine Lambda-specific container extending shared CoreContainer."""

    # Load config from YAML
    context_engine_config = providers.Configuration()
    # Load from YAML config
    context_engine_config.from_yaml(
        os.path.join(os.path.dirname(__file__), '..', 'config', 'context_engine_config.yaml')
    )
    logger.info("✅ Loaded ContextEngine config")
    # Inject table mapping directly from config
    table_mapping = context_engine_config.table_mapping

    # 🔌 Adapters
    dynamodb_adapter = providers.Singleton(
        DynamoDBAdapter,
        dynamodb_client=CoreContainer.aws_clients.provided.dynamodb_client,
        config=context_engine_config,
    )
    # 🧠 Router & Retriever wiring
    context_router = providers.Singleton(ContextRouter)

    retriever_factory = providers.Factory(
        RetrieverFactory,
        dynamodb_adapter=dynamodb_adapter,
        table_mapping=table_mapping
    )
    # BaseRetriever implementations
    structured_retriever = providers.Factory(StructuredRetriever)
    unstructured_retriever = providers.Factory(UnstructuredRetriever)
    session_memory_retriever = providers.Singleton(
        SessionMemoryStore,
        dynamodb_adapter=dynamodb_adapter)

    # 🚀 Main service
    context_engine_service = providers.Singleton(
        ContextEngineService,
        session_memory_retriever=session_memory_retriever,
        router=context_router,
        retriever_factory=retriever_factory
    )