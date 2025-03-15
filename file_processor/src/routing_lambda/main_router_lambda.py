from dependency_injector.wiring import inject, Provide

from file_processor.om_core.utils.aws.lambda_util.lambda_decorator import om_lambda_response
from file_processor.om_core.utils.logging.logger import Logger
from file_processor.services.routing_service.routing_service import RoutingService
from file_processor.src.routing_lambda.container import RoutingContainer


# ✅ Use Routing Container
container = RoutingContainer()

# ✅ Use centralized logger
logger = container.logger()

@om_lambda_response(success_status_code=200)
@logger.inject_lambda_context(correlation_id_path=Logger.OM_CORRELATION_ID_PATH)
@inject
def lambda_handler(event, context):
    """Main Lambda function to route processing based on file metadata."""

    # ✅ Initialize the container inside the handler
    container = RoutingContainer()
    container.init_resources()  # Ensure all resources are properly initialized

    # ✅ Resolve the routing service explicitly
    routing_service = container.routing_service()

    # ✅ Call the service directly
    response = routing_service.route_file(event)

    # ✅ Clean up resources (if necessary)
    container.shutdown_resources()

    return response

# ✅ Wire the container for dependency injection
container.wire(modules=[__name__])