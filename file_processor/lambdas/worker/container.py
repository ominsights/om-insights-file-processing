"""Worker Lambda container.

The container is intentionally a wiring map. Provider-selection logic lives in
factories/ and cold-start guardrails live in bootstrap/validation.py.
"""

from dependency_injector import containers, providers

from file_processor.bootstrap.config import build_worker_overrides, worker_config_path
from file_processor.bootstrap.validation import validate_worker_configuration
from file_processor.chunking import DocumentChunker
from file_processor.config.vertical_loader import VerticalConfigLoader
from file_processor.factories.embedder import create_embedder
from file_processor.factories.mongo import create_fp_mongo_client
from file_processor.factories.parser import create_llamaparse_parser, select_parser
from file_processor.factories.object_storage import create_object_storage_adapter
from file_processor.factories.chunk_indexes import create_chunk_indexes
from file_processor.adapters.parsers import BasicTextParser
from file_processor.processing.document_processor import DocumentProcessor
from file_processor.services.worker_service import WorkerService
from shared_layer.aws.clients import AwsClientProvider


class WorkerContainer(containers.DeclarativeContainer):
	"""Dependency map for Worker Lambda."""

	worker_config = providers.Configuration()
	worker_config.from_yaml(worker_config_path())
	worker_config.from_dict(build_worker_overrides())

	aws_clients = providers.Singleton(AwsClientProvider, config=worker_config)
	object_storage = providers.Singleton(create_object_storage_adapter, config=worker_config, aws_clients=aws_clients.provider)
	embedder = providers.Singleton(create_embedder, config=worker_config, aws_clients=aws_clients.provider)
	mongo_client = providers.Singleton(create_fp_mongo_client, config=worker_config, component="WorkerContainer")

	llamaparse_parser = providers.Factory(create_llamaparse_parser, config=worker_config)
	basic_text_parser = providers.Factory(BasicTextParser)
	document_parser = providers.Singleton(
		select_parser,
		llamaparse=llamaparse_parser.provider,
		basic_text=basic_text_parser.provider,
		config=worker_config,
	)

	document_chunker = providers.Factory(
		DocumentChunker,
		max_chunk_tokens=worker_config.chunking.max_chunk_tokens,
		overlap_tokens=worker_config.chunking.overlap_tokens,
		strategy=worker_config.chunking.strategy,
	)
	chunk_indexes = providers.Singleton(create_chunk_indexes, mongo_client=mongo_client, config=worker_config)
	vertical_config_loader = providers.Singleton(VerticalConfigLoader)

	document_processor = providers.Factory(
		DocumentProcessor,
		parser=document_parser,
		chunker=document_chunker,
		embedder=embedder,
		object_storage=object_storage,
		mongo_client=mongo_client,
		chunk_indexes=chunk_indexes,
		config=worker_config,
		vertical_loader=vertical_config_loader,
	)
	worker_service = providers.Factory(WorkerService, document_processor=document_processor)


__all__ = ["WorkerContainer", "validate_worker_configuration"]
