# file_processor/di/core_infra_container.py
"""
Core Infrastructure Container for File Processor.

Provides base infrastructure that can be reused across feature containers:
- Configuration loading
- AWS clients (S3, Bedrock)
- MongoDB client
- Telemetry

Architecture follows Context Engine pattern:
┌─────────────────────────────────────────────────────────────────────┐
│  CoreInfraContainer (Base Infrastructure)                           │
│  ├── config (YAML)                                                  │
│  ├── core (SharedLayer AWS clients)                                 │
│  ├── mongo_client                                                   │
│  ├── s3_adapter                                                     │
│  ├── bedrock_adapter                                                │
│  └── telemetry_coordinator                                          │
└─────────────────────────────────────────────────────────────────────┘
"""

import os
from typing import Any

import pymongo
from dependency_injector import containers, providers

from file_processor.config.validator import ConfigValidator
from file_processor.exceptions.configuration import ConfigurationError
from file_processor.observability import TelemetryCoordinator
from shared_layer.aws.adapters.bedrock_adapter import BedrockEmbeddingAdapter
from shared_layer.aws.adapters.s3_adapter import S3Adapter
from shared_layer.core_container import CoreContainer
from shared_layer.logging import StructuredLogger

logger = StructuredLogger.get_logger("file-processor")

# Config path (resolved once)
_CONFIG_PATH = os.path.join(
    os.path.dirname(__file__), '..', 'config', 
    'processing_lambdas_config', 'document_worker_config.yaml'
)


def _create_mongo_client(config: dict) -> pymongo.MongoClient:
    """
    Create MongoDB client from config.
    
    Priority:
      1. MONGODB_URI environment variable
      2. config mongodb.default_uri
    """
    uri = os.environ.get(
        "MONGODB_URI",
        config.get("mongodb", {}).get("default_uri", "mongodb://localhost:27017"),
    )
    logger.info(
        "Connecting to MongoDB",
        component="CoreInfraContainer",
        uri_source="env" if os.environ.get("MONGODB_URI") else "config"
    )
    return pymongo.MongoClient(uri)


def validate_core_configuration(container: containers.DeclarativeContainer) -> None:
    """
    Validate core infrastructure configuration.
    
    Extracts config from container and runs validation.
    """
    try:
        # Extract config dict from container
        config_dict = {
            's3': {
                'documents_bucket': container.config.s3.documents_bucket(),
                'region': container.config.s3.region(),
            },
            'bedrock': {
                'model_id': container.config.bedrock.model_id(),
                'dimensions': container.config.bedrock.dimensions(),
                'region': container.config.bedrock.region(),
            },
            'chunking': {
                'strategy': container.config.chunking.strategy(),
                'max_chunk_tokens': container.config.chunking.max_chunk_tokens(),
                'overlap_tokens': container.config.chunking.overlap_tokens(),
            },
            'mongodb': {
                'database': container.config.mongodb.database(),
            },
        }
        
        ConfigValidator.validate_required_keys(config_dict)
        ConfigValidator.validate_numeric_ranges(config_dict)
        
    except ConfigurationError:
        raise
    except Exception as e:
        raise ConfigurationError(
            f"Failed to extract configuration for validation: {str(e)}",
            details={"error": str(e)}
        )
    
    logger.info("Core infrastructure configuration validated successfully")


class CoreInfraContainer(containers.DeclarativeContainer):
    """
    Core Infrastructure Container.
    
    Provides base infrastructure components shared across all
    feature containers. Extend this for feature-specific containers.
    
    Components:
    - config: YAML configuration
    - core: SharedLayer AWS clients
    - mongo_client: MongoDB connection
    - s3_adapter: S3 operations
    - bedrock_adapter: Embedding generation
    - telemetry_coordinator: Observability
    
    To extend:
        class MyFeatureContainer(CoreInfraContainer):
            my_service = providers.Singleton(MyService, ...)
    """
    
    # ───────────────────────────────────────────────────────────────────────
    # CONFIGURATION
    # ───────────────────────────────────────────────────────────────────────
    
    config = providers.Configuration()
    config.from_yaml(_CONFIG_PATH)
    
    # ───────────────────────────────────────────────────────────────────────
    # SHARED LAYER (AWS Clients)
    # ───────────────────────────────────────────────────────────────────────
    
    core = providers.Container(CoreContainer)
    
    # ───────────────────────────────────────────────────────────────────────
    # DATA STORES
    # ───────────────────────────────────────────────────────────────────────
    
    mongo_client = providers.Singleton(
        _create_mongo_client,
        config=config,
    )
    
    # ───────────────────────────────────────────────────────────────────────
    # AWS ADAPTERS
    # ───────────────────────────────────────────────────────────────────────
    
    s3_adapter = providers.Singleton(
        S3Adapter,
        config=config,
    )
    
    bedrock_adapter = providers.Singleton(
        BedrockEmbeddingAdapter,
        bedrock_client=core.aws_clients.provided.bedrock_client,
        config=config,
    )
    
    # ───────────────────────────────────────────────────────────────────────
    # OBSERVABILITY
    # ───────────────────────────────────────────────────────────────────────
    
    telemetry_coordinator = providers.Singleton(
        TelemetryCoordinator,
        min_log_level=config.observability.min_log_level if hasattr(config, 'observability') else "INFO",
    )
