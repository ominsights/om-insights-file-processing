import json
import logging
import os
import sys
from typing import Dict, Any

# Add the project root directory to the sys.path to resolve the imports
project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.append(project_root)

from dependency_injector.wiring import inject, Provide
from file_processor.dependency_injection.container import Container
from file_processor.services.csv_file_processor.file_processor_service import FileProcessorService

# Configure logging
logger = logging.getLogger()
logger.setLevel(logging.INFO)

# ✅ Initialize Dependency Injection Container
container = Container()
container.init_resources()
container.wire(modules=["file_processor.src.routing_lambda.main_router_lambda"])

@inject
def lambda_handler(
    event: Dict[str, Any],
    context: Any,
    file_processor_service: FileProcessorService = Provide[Container.file_processor_service]
) -> Dict[str, Any]:
    """
    AWS Lambda function to process S3 events from SQS.

    Parameters:
    - event: AWS Lambda event object (SQS event containing S3 info).
    - context: AWS Lambda context object.
    - file_processor_service: Injected service for processing files.

    Returns:
    - JSON response confirming processing.
    """
    try:
        # ✅ Ensure dependency is correctly resolved
        if isinstance(file_processor_service, Provide):
            logger.warning("file_processor_service is not injected properly, resolving manually...")
            file_processor_service = container.file_processor_service()
        return file_processor_service.process_event(event)
    except Exception as e:
        logger.error(f"Unhandled exception in lambda_handler: {str(e)}", exc_info=True)
        return {
            "statusCode": 500,
            "body": json.dumps({
                "message": "Internal server error",
                "error": str(e)
            })
        }