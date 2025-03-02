import json
import boto3
import csv
import os
import logging
import os
import sys
from typing import Dict, Any
# Add the parent directory to the sys.path to resolve the imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from dependency_injector.wiring import inject, Provide
from file_processor.dependency_injection.container import Container
from file_processor.services.file_processor_service import FileProcessorService

# Configure logging
logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Initialize the container
container = Container()
container.wire(modules=[__name__])

@inject
def lambda_handler(
    event: Dict[str, Any], 
    context: Any,
    file_processor_service: FileProcessorService = Provide[Container.file_processor_service]
) -> Dict[str, Any]:
    """
    Lambda function to process SQS messages triggered by S3 events.
    
    Uses dependency injection to delegate processing to the FileProcessorService.

    Parameters:
    - event: The event data passed by SQS (contains S3 event details).
    - context: AWS Lambda context object.
    - file_processor_service: Injected service for file processing.

    Returns:
    - JSON response confirming processing.
    """
    try:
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

if __name__ == "__main__":
    # For local testing
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8001, reload=True)