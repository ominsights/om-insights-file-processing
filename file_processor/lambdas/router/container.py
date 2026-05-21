"""Router Lambda container.

Thin composition root: config, storage/gate dependencies, and SQS forwarding.
No parser/chunker/embedder imports belong here.
"""

from dependency_injector import containers, providers

from file_processor.bootstrap.config import build_router_overrides, router_config_path
from file_processor.bootstrap.validation import validate_router_configuration
from file_processor.config.vertical_loader import VerticalConfigLoader
from file_processor.factories.object_storage import create_object_storage_adapter
from file_processor.factories.mongo import create_fp_mongo_client
from file_processor.ingestion.gate import DocumentGate
from file_processor.services.router_service import RouterService
from shared_layer.aws.clients import AwsClientProvider


def _sqs_client(aws_clients: AwsClientProvider):
	return aws_clients.sqs_client


class RouterContainer(containers.DeclarativeContainer):
	"""Dependency map for Router Lambda."""

	router_config = providers.Configuration()
	router_config.from_yaml(router_config_path())
	router_config.from_dict(build_router_overrides())

	aws_clients = providers.Singleton(AwsClientProvider, config=router_config)
	sqs_client = providers.Singleton(_sqs_client, aws_clients=aws_clients)

	object_storage = providers.Singleton(create_object_storage_adapter, config=router_config, aws_clients=aws_clients.provider)
	mongo_client = providers.Singleton(create_fp_mongo_client, config=router_config, component="RouterContainer")
	vertical_config_loader = providers.Singleton(VerticalConfigLoader)

	gate_service = providers.Factory(
		DocumentGate,
		mongo_client=mongo_client,
		object_storage=object_storage,
		config=router_config,
		vertical_loader=vertical_config_loader,
	)
	router_service = providers.Factory(
		RouterService,
		gate_service=gate_service,
		sqs_client=sqs_client,
		worker_queue_url=router_config.sqs.worker_queue_url,
	)


__all__ = ["RouterContainer", "validate_router_configuration"]
