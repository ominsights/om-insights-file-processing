import os
from dependency_injector import containers, providers
from file_processor.services.routing_service.routing_service import RoutingService
from file_processor.adapters.sqs_adapter import SQSAdapter
from file_processor.utils.logging.logger import Logger

class Container(containers.DeclarativeContainer):

    config = providers.Configuration()

    # Load configuration
    config.from_yaml(os.path.join(os.path.dirname(__file__), '..', '..', 'config', 'infra_config','routing_config.yaml'))

    # Providers
    logger = providers.Singleton(Logger)

    sqs_adapter = providers.Singleton(
        SQSAdapter,
        config=config,
        logger=logger
    )

    routing_service = providers.Singleton(
        RoutingService,
        sqs_adapter=sqs_adapter,
        config=config,
        logger=logger
    )

    # Add wiring configuration
    wiring_config = containers.WiringConfiguration(modules=[
        "file_processor.src.routing_lambda.main_router_lambda"
    ])