# file_processor/di/__init__.py
"""
Dependency Injection containers for File Processor.

Architecture:
┌─────────────────────────────────────────────────────────────────────┐
│  CoreInfraContainer (Base Infrastructure)                           │
│  ├── config (YAML)                                                  │
│  ├── core (SharedLayer AWS clients)                                 │
│  ├── mongo_client                                                   │
│  ├── s3_adapter                                                     │
│  ├── bedrock_adapter                                                │
│  └── telemetry_coordinator                                          │
└─────────────────────────────────────────────────────────────────────┘
                              │
                              │ extends
                              ▼
┌─────────────────────────────────────────────────────────────────────┐
│  DocumentProcessingContainer (Feature Container)                    │
│  ├── parsers (LlamaParse, BasicText)                                │
│  ├── chunker                                                        │
│  ├── vector_stores (MongoDB, S3 Vectors)                            │
│  ├── gate_service                                                   │
│  └── document_processing_service                                    │
└─────────────────────────────────────────────────────────────────────┘
"""

from file_processor.di.core_infra_container import (
    CoreInfraContainer,
    validate_core_configuration,
)
from file_processor.di.document_processing_container import (
    DocumentProcessingContainer,
    validate_container_configuration,
)

__all__ = [
    "CoreInfraContainer",
    "DocumentProcessingContainer",
    "validate_core_configuration",
    "validate_container_configuration",
]
