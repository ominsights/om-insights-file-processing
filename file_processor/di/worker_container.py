# file_processor/di/worker_container.py
"""
Worker Lambda DI Container.

Heavy container for document processing pipeline.
Includes all processing components (parser, chunker, embedder, vector stores).

Responsibilities:
  - Parser (LlamaParse primary, BasicText fallback)
  - Chunker (header-based + recursive)
  - Embedder (Bedrock Titan v2)
  - Vector Stores (MongoDB + S3 Vectors dual-write)
  - Document Processor (orchestrates pipeline)
  - Vertical Config Loader (for vertical-specific settings)

ALL values come from document_worker_config.yaml — nothing hardcoded (Lesson 7).
Vertical-specific settings (parsing, chunking, vectors) from verticals_config.yaml.
Follows Context Engine DI patterns (Lesson 3).
"""
import os

from dependency_injector import containers, providers

from file_processor.chunking import DocumentChunker
from file_processor.config.vertical_loader import VerticalConfigLoader
from file_processor.exceptions import ConfigurationError
from file_processor.parsing import LlamaParseParser, BasicTextParser
from file_processor.processing.pipeline import DocumentProcessor
from file_processor.services.worker_service import WorkerService
from file_processor.storage.mongodb_store import MongoDBVectorStore
from shared_layer.aws.adapters.bedrock_adapter import BedrockEmbeddingAdapter
from shared_layer.aws.adapters.s3_adapter import S3Adapter
from shared_layer.aws.adapters.s3_vectors_store import S3VectorsStore
from shared_layer.core_container import CoreContainer
from shared_layer.logging import StructuredLogger

logger=StructuredLogger.get_logger("worker-container")

# ── Config path ────────────────────────────────────────────────────────────
_CONFIG_PATH=os.path.join(os.path.dirname(__file__), "..", "config", "processing_lambdas_config",
						  "document_worker_config.yaml", )


def _create_mongo_client(config):
	"""Create MongoDB client from config.

	Priority:
	  1. MONGODB_URI environment variable
	  2. config mongodb.default_uri
	"""
	import pymongo
	
	uri=os.environ.get("MONGODB_URI", config.get("mongodb", {}).get("default_uri", "mongodb://localhost:27017"), )
	logger.info("Connecting to MongoDB", component="WorkerContainer",
				uri_source="env" if os.environ.get("MONGODB_URI") else "config", )
	return pymongo.MongoClient(uri)


class WorkerContainer(CoreContainer):
	"""
	Worker Lambda DI Container.

	Heavy container for document processing:
	- Parser (LlamaParse + BasicText fallback)
	- Chunker (header-based + recursive)
	- Embedder (Bedrock Titan v2)
	- Vector Stores (MongoDB + S3 Vectors)
	- Document Processor (pipeline orchestrator)

	Lambda Specs (from design doc):
	  - Memory: 1024 MB
	  - Timeout: 5 min
	  - Concurrency: 20
	"""
	
	wiring_config=containers.WiringConfiguration(modules=["file_processor.src.worker_handler"])
	
	# ── Config ──────────────────────────────────────────────────────────────
	
	worker_config=providers.Configuration()
	worker_config.from_yaml(_CONFIG_PATH)
	
	# ── S3 Adapter ──────────────────────────────────────────────────────────
	
	s3_adapter=providers.Singleton(S3Adapter, config=worker_config)
	
	# ── Bedrock Adapter (embeddings) ────────────────────────────────────────
	
	bedrock_adapter=providers.Singleton(BedrockEmbeddingAdapter,
										bedrock_client=CoreContainer.aws_clients.provided.bedrock_client,
										config=worker_config, )
	
	# ── MongoDB Client ──────────────────────────────────────────────────────
	
	mongo_client=providers.Singleton(_create_mongo_client, config=worker_config)
	
	# ═══════════════════════════════════════════════════════════════════════
	# PARSERS
	# ═══════════════════════════════════════════════════════════════════════
	
	llamaparse_parser=providers.Factory(LlamaParseParser, api_key=os.environ.get("LLAMAPARSE_API_KEY", ""),
										result_type=worker_config.llamaparse.result_type,
										language=worker_config.llamaparse.language,
										num_workers=worker_config.llamaparse.num_workers,
										skip_diagonal_text=worker_config.llamaparse.skip_diagonal_text,
										page_separator=worker_config.llamaparse.page_separator,
										verbose=worker_config.llamaparse.verbose, )
	
	basic_text_parser=providers.Factory(BasicTextParser)
	
	# Auto-select: LlamaParse if API key is set, otherwise BasicText (with logging)
	def _select_parser():
		if os.environ.get("LLAMAPARSE_API_KEY"):
			logger.info("Using LlamaParseParser (LLAMAPARSE_API_KEY is set)", component="WorkerContainer")
			return llamaparse_parser()
		logger.warning("Using BasicTextParser fallback — LLAMAPARSE_API_KEY not set. "
					   "Parsing quality will be reduced (no Markdown structure, no table extraction). "
					   "Set LLAMAPARSE_API_KEY environment variable to enable LlamaParse.", component="WorkerContainer")
		return basic_text_parser()
	
	document_parser=providers.Singleton(_select_parser)
	
	# ═══════════════════════════════════════════════════════════════════════
	# CHUNKER
	# ═══════════════════════════════════════════════════════════════════════
	
	document_chunker=providers.Factory(DocumentChunker, max_chunk_tokens=worker_config.chunking.max_chunk_tokens,
									   overlap_tokens=worker_config.chunking.overlap_tokens,
									   strategy=worker_config.chunking.strategy, )
	
	# ═══════════════════════════════════════════════════════════════════════
	# VECTOR STORES (dual-write: MongoDB + S3 Vectors)
	# ═══════════════════════════════════════════════════════════════════════
	
	mongodb_vector_store=providers.Singleton(MongoDBVectorStore, mongo_client=mongo_client, config=worker_config, )
	
	s3_vectors_store=providers.Singleton(S3VectorsStore, config=worker_config)
	
	# ═══════════════════════════════════════════════════════════════════════
	# VERTICAL CONFIG LOADER
	# ═══════════════════════════════════════════════════════════════════════
	
	vertical_config_loader=providers.Singleton(VerticalConfigLoader)
	
	# ═══════════════════════════════════════════════════════════════════════
	# DOCUMENT PROCESSOR (pipeline orchestrator)
	# ═══════════════════════════════════════════════════════════════════════
	
	document_processor=providers.Factory(DocumentProcessor, parser=document_parser, chunker=document_chunker,
										 bedrock_adapter=bedrock_adapter, s3_adapter=s3_adapter,
										 mongo_client=mongo_client,
										 vector_stores=providers.List(mongodb_vector_store, s3_vectors_store),
										 config=worker_config, vertical_loader=vertical_config_loader, )
	
	# ═══════════════════════════════════════════════════════════════════════
	# WORKER SERVICE (business logic — injected into handler)
	# ═══════════════════════════════════════════════════════════════════════
	
	worker_service=providers.Factory(WorkerService, document_processor=document_processor, )


def validate_worker_configuration(container: WorkerContainer) -> None:
	"""Validate Worker container configuration."""
	try:
		# Check required config values
		s3_bucket=container.worker_config.s3.documents_bucket()
		if not s3_bucket:
			raise ConfigurationError(message="S3 documents bucket is required",
									 details={"config_key": "s3.documents_bucket"}, )
		
		bedrock_model=container.worker_config.bedrock.model_id()
		if not bedrock_model:
			raise ConfigurationError(message="Bedrock model ID is required",
									 details={"config_key": "bedrock.model_id"}, )
		
		logger.info("Worker configuration validated successfully")
	except ConfigurationError:
		raise
	except Exception as e:
		raise ConfigurationError(message=f"Worker configuration validation failed: {e}", details={"error": str(e)},
								 cause=e, )