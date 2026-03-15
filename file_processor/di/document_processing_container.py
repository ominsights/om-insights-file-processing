# file_processor/di/document_processing_container.py
"""
Document Processing Feature Container.

Extends CoreInfraContainer with document processing specific components:
- Parsers (LlamaParse, BasicText)
- Chunker
- Vector Stores (MongoDB, S3 Vectors)
- Gate Service
- Document Processing Service

Architecture:
┌─────────────────────────────────────────────────────────────────────┐
│  CoreInfraContainer (inherited)                                     │
│  ├── config, core, mongo_client                                     │
│  ├── s3_adapter, bedrock_adapter                                    │
│  └── telemetry_coordinator                                          │
├─────────────────────────────────────────────────────────────────────┤
│  DocumentProcessingContainer (this file)                            │
│  ├── Parsers (llamaparse_parser, basic_text_parser)                 │
│  ├── Chunker (document_chunker)                                     │
│  ├── Vector Stores (mongodb_vector_store, s3_vectors_store)         │
│  ├── Gate Service (gate_service)                                    │
│  └── Service (document_processing_service)                          │
└─────────────────────────────────────────────────────────────────────┘
"""

import os

from dependency_injector import containers, providers

from file_processor.data_formatters.processors.document.chunker import DocumentChunker
from file_processor.data_formatters.processors.document.parser_interface import (
    LlamaParseParser,
    BasicTextParser,
)
from file_processor.di.core_infra_container import (
    CoreInfraContainer,
    validate_core_configuration,
)
from file_processor.exceptions.configuration import ConfigurationError
from file_processor.service.document_processing_service import DocumentProcessingService
from file_processor.services.impl.document_gate_service import DocumentGateService
from file_processor.services.vector_store.mongodb_vector_store import MongoDBVectorStore
from file_processor.services.vector_store.s3_vectors_store import S3VectorsStore
from shared_layer.logging import StructuredLogger

logger = StructuredLogger.get_logger("file-processor")


def validate_container_configuration(container: containers.DeclarativeContainer) -> None:
    """Validate full Document Processing configuration."""
    # First validate core infrastructure
    validate_core_configuration(container)
    
    # Validate S3 Vectors config if enabled
    try:
        s3_vectors_enabled = container.config.s3_vectors.enabled()
        if s3_vectors_enabled:
            bucket = container.config.s3_vectors.bucket()
            if not bucket:
                raise ConfigurationError(
                    "S3 Vectors bucket is required when enabled",
                    config_key="s3_vectors.bucket"
                )
    except ConfigurationError:
        raise
    except Exception as e:
        # S3 Vectors config is optional, ignore if not present
        logger.debug(f"S3 Vectors config not found (optional): {e}")
    
    logger.info("Document Processing configuration validated successfully")


class DocumentProcessingContainer(CoreInfraContainer):
    """
    Document Processing Feature Container.
    
    Extends CoreInfraContainer with document processing components.
    Inherits all core infrastructure (config, stores, adapters, telemetry).
    
    Components added:
    - Parsers (LlamaParse primary, BasicText fallback)
    - Document chunker
    - Vector stores (MongoDB + S3 Vectors for dual-write)
    - Gate service (validation)
    - Document processing service (orchestrator)
    
    Usage:
        container = DocumentProcessingContainer()
        validate_container_configuration(container)
        service = container.document_processing_service()
    """
    
    wiring_config = containers.WiringConfiguration(
        modules=["file_processor.src.processing_lambdas.document.handler"]
    )
    
    # ═══════════════════════════════════════════════════════════════════════════
    # PARSERS
    # ═══════════════════════════════════════════════════════════════════════════
    
    llamaparse_parser = providers.Factory(
        LlamaParseParser,
        api_key=os.environ.get("LLAMAPARSE_API_KEY", ""),
        result_type=CoreInfraContainer.config.llamaparse.result_type,
    )
    
    basic_text_parser = providers.Factory(BasicTextParser)
    
    # Auto-select: LlamaParse if API key is set, otherwise BasicText
    document_parser = providers.Selector(
        lambda: "llamaparse" if os.environ.get("LLAMAPARSE_API_KEY") else "basic",
        llamaparse=llamaparse_parser,
        basic=basic_text_parser,
    )
    
    # ═══════════════════════════════════════════════════════════════════════════
    # CHUNKER
    # ═══════════════════════════════════════════════════════════════════════════
    
    document_chunker = providers.Factory(
        DocumentChunker,
        max_chunk_tokens=CoreInfraContainer.config.chunking.max_chunk_tokens,
        overlap_tokens=CoreInfraContainer.config.chunking.overlap_tokens,
        strategy=CoreInfraContainer.config.chunking.strategy,
    )
    
    # ═══════════════════════════════════════════════════════════════════════════
    # VECTOR STORES
    # ═══════════════════════════════════════════════════════════════════════════
    
    mongodb_vector_store = providers.Singleton(
        MongoDBVectorStore,
        mongo_client=CoreInfraContainer.mongo_client,
        config=CoreInfraContainer.config,
    )
    
    s3_vectors_store = providers.Singleton(
        S3VectorsStore,
        config=CoreInfraContainer.config,
    )
    
    # ═══════════════════════════════════════════════════════════════════════════
    # GATE SERVICE
    # ═══════════════════════════════════════════════════════════════════════════
    
    gate_service = providers.Factory(
        DocumentGateService,
        mongo_client=CoreInfraContainer.mongo_client,
        s3_adapter=CoreInfraContainer.s3_adapter,
        config=CoreInfraContainer.config,
    )
    
    # ═══════════════════════════════════════════════════════════════════════════
    # DOCUMENT PROCESSING SERVICE
    # ═══════════════════════════════════════════════════════════════════════════
    
    document_processing_service = providers.Singleton(
        DocumentProcessingService,
        parser=document_parser,
        chunker=document_chunker,
        embedder=CoreInfraContainer.bedrock_adapter,
        vector_stores=providers.List(mongodb_vector_store, s3_vectors_store),
        s3_adapter=CoreInfraContainer.s3_adapter,
        mongo_client=CoreInfraContainer.mongo_client,
        gate_service=gate_service,
        telemetry=CoreInfraContainer.telemetry_coordinator,
        config=CoreInfraContainer.config,
    )
