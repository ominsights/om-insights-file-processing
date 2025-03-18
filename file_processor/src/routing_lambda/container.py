import os

from dependency_injector import providers, containers

from file_processor.repository.dynamodb.dynamo_repository import DynamoRepository
from file_processor.adapters.sqs_adapter import SQSAdapter
from file_processor.om_core.core_container import CoreContainer
from file_processor.services.routing_service.routing_service import RoutingService

class RoutingContainer(CoreContainer):
    """Routing Lambda-specific container, extending core utilities."""

    # ✅ Routing Lambda-Specific Config
    routing_config = providers.Configuration()

    # Load Routing Lambda config
    routing_config.from_yaml(os.path.join(os.path.dirname(__file__), '..', '..', 'config', 'infra_config', 'routing_config.yaml'))

    # ✅ Override SQS Adapter (If Routing Lambda needs a different config)
    sqs_adapter = providers.Singleton(
        SQSAdapter,
        config=routing_config,  # Uses Routing Lambda's specific config
        logger=CoreContainer.logger
    )
    dynamo_repository = providers.Singleton(
        DynamoRepository,
        dynamodb_client=CoreContainer.aws_clients.provided.dynamodb_client,  # 🔹 Now using AWSClientProvider
        config=routing_config,
        logger=CoreContainer.logger
    )
    # ✅ Routing Service (Only available for this Lambda)
    routing_service = providers.Singleton(
        RoutingService,
        dynamo_repository=dynamo_repository,
        sqs_adapter=sqs_adapter,
        config=routing_config,
        logger=CoreContainer.logger
    )

    # ✅ Wiring (Only for Routing Lambda)
    wiring_config = containers.WiringConfiguration(modules=[
        "file_processor.src.routing_lambda.main_router_lambda"
    ])

    def route_file(self, event):
        """Exposed method to handle file routing."""
        return self.routing_service().route_file(event)