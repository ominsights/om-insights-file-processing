# file_processor/src/processing_lambdas/document/container.py
"""
DI Container for the Document Processing Lambda.

ALL values come from document_worker_config.yaml — nothing is hardcoded (Lesson 7).
Follows Context Engine DI patterns (Lesson 3).

Provides:
  - Gate Service (validates requests — duplicates, limits, rate)
  - Worker Service (parse → chunk → embed → store pipeline)
  - Vector Stores (MongoDB primary + S3 Vectors stub for dual-write Phase 1)
"""
import os

from dependency_injector import providers

from file_processor.data_formatters.processors.document.chunker import DocumentChunker
from file_processor.data_formatters.processors.document.document_processor import DocumentProcessor
from file_processor.data_formatters.processors.document.parser_interface import (LlamaParseParser, BasicTextParser)
from file_processor.services.impl.document_gate_service import DocumentGateService
from file_processor.services.impl.document_worker_service_impl import DocumentWorkerServiceImpl
from file_processor.services.vector_store.mongodb_vector_store import MongoDBVectorStore
from file_processor.services.vector_store.s3_vectors_store import S3VectorsStore
from shared_layer.aws.adapters.bedrock_adapter import BedrockEmbeddingAdapter
from shared_layer.aws.adapters.s3_vectors_adapter import S3VectorsAdapter
from shared_layer.aws.adapters.s3_adapter import S3Adapter
from shared_layer.core_container import CoreContainer
from shared_layer.logging import StructuredLogger

logger=StructuredLogger.get_logger("document-container")

# ── Config path (resolved once) ────────────────────────────────────────────
_CONFIG_PATH=os.path.join(os.path.dirname(__file__), '..', '..', '..', 'config', 'processing_lambdas_config',
	'document_worker_config.yaml')


def _create_mongo_client(config):
	"""Create MongoDB client from config.

	Priority:
	  1. MONGODB_URI environment variable (set in Lambda env or .env)
	  2. config mongodb.default_uri (from document_worker_config.yaml)
	"""
	import pymongo
	uri=os.environ.get("MONGODB_URI", config.get("mongodb", {}).get("default_uri", "mongodb://localhost:27017"), )
	logger.info("Connecting to MongoDB", component="DocumentContainer",
				uri_source="env" if os.environ.get("MONGODB_URI") else "config")
	return pymongo.MongoClient(uri)


class DocumentContainer(CoreContainer):
	"""Document Processing Lambda container — extends CoreContainer.

	ALL configuration comes from document_worker_config.yaml:
	  - S3 bucket names (standard + vectors)
	  - LlamaParse settings
	  - Bedrock model config
	  - Chunking parameters
	  - MongoDB connection
	  - Processing limits (for gate service)
	  - S3 Vectors toggle (for dual-write migration)
	"""
	
	# ── Config ──────────────────────────────────────────────────────────────
	
	document_config=providers.Configuration()
	document_config.from_yaml(_CONFIG_PATH)
	
	# ── S3 Adapter ──────────────────────────────────────────────────────────
	
	s3_adapter=providers.Singleton(S3Adapter, config=document_config)
	
	# ── Bedrock Adapter ─────────────────────────────────────────────────────
	
	bedrock_adapter=providers.Singleton(BedrockEmbeddingAdapter,
		bedrock_client=CoreContainer.aws_clients.provided.bedrock_client, config=document_config, )
	
	# ── MongoDB Client (URI from config, overridable via env var) ───────────
	
	mongo_client=providers.Singleton(_create_mongo_client, config=document_config, )
	
	# ── Parser (LlamaParse primary, BasicText fallback) ─────────────────────
	
	llamaparse_parser=providers.Factory(LlamaParseParser, api_key=os.environ.get("LLAMAPARSE_API_KEY", ""),
		result_type=document_config.llamaparse.result_type, )
	
	basic_text_parser=providers.Factory(BasicTextParser)
	
	# Auto-select: LlamaParse if API key is set, otherwise BasicText
	document_parser=providers.Selector(lambda: "llamaparse" if os.environ.get("LLAMAPARSE_API_KEY") else "basic",
		llamaparse=llamaparse_parser, basic=basic_text_parser, )
	
	# ── Chunker (all params from config) ────────────────────────────────────
	
	document_chunker=providers.Factory(DocumentChunker, max_chunk_tokens=document_config.chunking.max_chunk_tokens,
		overlap_tokens=document_config.chunking.overlap_tokens, strategy=document_config.chunking.strategy, )
	
	# ── Vector Stores (dual-write: MongoDB primary + S3 Vectors stub) ───────
	
	mongodb_vector_store=providers.Singleton(MongoDBVectorStore, mongo_client=mongo_client, config=document_config, )
	
	s3_vectors_adapter=providers.Singleton(S3VectorsAdapter, config=document_config, )
	
	s3_vectors_store=providers.Singleton(S3VectorsStore, s3_vectors_adapter=s3_vectors_adapter, config=document_config, )
	
	# ── Document Processor (core pipeline — all config-driven) ──────────────
	
	document_processor=providers.Factory(DocumentProcessor, parser=document_parser, chunker=document_chunker,
		bedrock_adapter=bedrock_adapter, s3_adapter=s3_adapter, mongo_client=mongo_client,
		vector_stores=providers.List(mongodb_vector_store, s3_vectors_store), config=document_config, )
	
	# ── Gate Service (limits from config) ───────────────────────────────────
	
	gate_service=providers.Factory(DocumentGateService, mongo_client=mongo_client, s3_adapter=s3_adapter,
		config=document_config, )
	
	# ── Worker Service ──────────────────────────────────────────────────────
	
	worker_service=providers.Factory(DocumentWorkerServiceImpl, document_processor=document_processor, )