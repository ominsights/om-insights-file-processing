# file_processor/src/routing_lambda/container.py

import os

from dependency_injector import providers

from file_processor.services.impl.routing_service_impl import RoutingServiceImpl
from shared_layer.core_container import CoreContainer


class RoutingContainer(CoreContainer):
    """Routing Lambda-specific container, extending core utilities."""

    # ✅ Load Routing Lambda-specific config
    routing_config = providers.Configuration()

    routing_config.from_yaml(
        os.path.join(
            os.path.dirname(__file__),
            "..", "..", "config", "infra_config", "routing_config.yaml"
        )
    )

    routing_service = providers.Singleton(
        RoutingServiceImpl,
        dynamo_repository=CoreContainer.dynamo_repository,
        sqs_adapter=CoreContainer.sqs_adapter,
        ssm_client=CoreContainer.aws_clients.provided.ssm_client,
        config=routing_config
    )

    #remove loggers from adapters
