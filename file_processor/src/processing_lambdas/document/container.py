# file_processor/src/processing_lambdas/document/container.py
"""
DI Container for the Document Processing Lambda.

Follows the SalesWorkerContainer pattern exactly:
  - Extends CoreContainer
  - Uses CoreContainer.aws_clients.provided.bedrock_client
  - S3Adapter takes config dict
  - BedrockEmbeddingAdapter takes bedrock_client + config

Provides both Gate and Worker services:
  - DocumentGateService (validates requests)
  - DocumentWorkerServiceImpl (processes documents)
"""
import os

from dependency_injector import containers, providers

from file_processor.data_formatters.processors.document.chunker import DocumentChunker
from file_processor.data_formatters.processors.document.document_processor import DocumentProcessor
from file_processor.data_formatters.processors.document.parser_interface import (
    LlamaParseParser,
    BasicTextParser,
)
from file_processor.services.impl.document_gate_service import DocumentGateService
from file_processor.services.impl.document_worker_service_impl import DocumentWorkerServiceImpl
from shared_layer.aws.adapters.bedrock_adapter import BedrockEmbeddingAdapter
from shared_layer.aws.adapters.s3_adapter import S3Adapter
from shared_layer.core_container import CoreContainer
from shared_layer.logging.logger import Logger

logger = Logger()


def _create_mongo_client():
    """Create MongoDB client from environment variable or default."""
    import pymongo
    uri = os.environ.get("MONGODB_URI", "mongodb://localhost:27017/ominsights")
    return pymongo.MongoClient(uri)


class DocumentContainer(CoreContainer):
    """Document Processing Lambda container — extends CoreContainer.

    Mirrors SalesWorkerContainer pattern:
    - Config loaded from YAML
    - S3Adapter takes config
    - BedrockEmbeddingAdapter takes aws_clients.bedrock_client + config
    """

    # ── Config ──────────────────────────────────────────────────────────────

    document_config = providers.Configuration()
    document_config.from_yaml(
        os.path.join(
            os.path.dirname(__file__), '..', '..', '..', 'config',
            'processing_lambdas_config', 'document_worker_config.yaml'
        )
    )

    # ── S3 Adapter (same pattern as SalesWorkerContainer) ───────────────────

    s3_adapter = providers.Singleton(
        S3Adapter,
        config=document_config,
    )

    # ── Bedrock Adapter (same wiring as SalesWorkerContainer) ───────────────
    # Uses CoreContainer.aws_clients.provided.bedrock_client

    bedrock_adapter = providers.Singleton(
        BedrockEmbeddingAdapter,
        bedrock_client=CoreContainer.aws_clients.provided.bedrock_client,
        config=document_config,
    )

    # ── MongoDB Client ──────────────────────────────────────────────────────

    mongo_client = providers.Singleton(_create_mongo_client)

    # ── Parser (LlamaParse primary, BasicText fallback) ─────────────────────

    llamaparse_parser = providers.Factory(
        LlamaParseParser,
        api_key=os.environ.get("LLAMAPARSE_API_KEY", ""),
        result_type="markdown",
    )

    basic_text_parser = providers.Factory(
        BasicTextParser,
    )

    # Auto-select: LlamaParse if API key is set, otherwise BasicText
    document_parser = providers.Selector(
        lambda: "llamaparse" if os.environ.get("LLAMAPARSE_API_KEY") else "basic",
        llamaparse=llamaparse_parser,
        basic=basic_text_parser,
    )

    # ── Chunker ─────────────────────────────────────────────────────────────

    document_chunker = providers.Factory(
        DocumentChunker,
        max_chunk_tokens=500,
        overlap_tokens=50,
        strategy="header_based",
    )

    # ── Document Processor (core pipeline) ──────────────────────────────────

    document_processor = providers.Factory(
        DocumentProcessor,
        parser=document_parser,
        chunker=document_chunker,
        bedrock_adapter=bedrock_adapter,
        s3_adapter=s3_adapter,
        mongo_client=mongo_client,
        chunks_bucket="ominsights-documents",
    )

    # ── Gate Service ────────────────────────────────────────────────────────

    gate_service = providers.Factory(
        DocumentGateService,
        mongo_client=mongo_client,
        s3_adapter=s3_adapter,
    )

    # ── Worker Service ──────────────────────────────────────────────────────

    worker_service = providers.Factory(
        DocumentWorkerServiceImpl,
        document_processor=document_processor,
    )
