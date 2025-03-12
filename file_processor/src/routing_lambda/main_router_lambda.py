import os
from dependency_injector.wiring import inject, Provide
from file_processor.src.routing_lambda.container import Container
from file_processor.services.routing_service.routing_service import RoutingService
from file_processor.utils.logging.logger import Logger
from sentence_transformers import SentenceTransformer


# ✅ Dependency Injection & Logging
container = Container()

# Use centralized logger
logger = container.logger()

@logger.inject_lambda_context(correlation_id_path=Logger.OM_CORRELATION_ID_PATH)
@inject
def lambda_handler(
    event, 
    context, 
    routing_service: RoutingService = Provide[Container.routing_service]
):
    """Main Lambda function to route processing based on file metadata."""
    return routing_service.route_file(event)

# Wire the container to allow dependency injection in the lambda_handler
container.wire(modules=[__name__])