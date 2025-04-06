"""
Lambda entrypoint for the Context Engine.
Receives API Gateway input, invokes the context engine service,
and returns a structured JSON response.
"""
import json
from typing import Dict, Any
from context_engine.service.context_engine_service import ContextEngineService
from context_engine.src.container import ContextEngineContainer
from shared_layer.logging.logger import Logger
from shared_layer.model.response import Response

# Container bootstrapping
container = ContextEngineContainer()
engine: ContextEngineService = container.context_engine_service()
logger = container.logger()

@logger.inject_lambda_context(correlation_id_path=Logger.OM_CORRELATION_ID_PATH)
def lambda_handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """
    Lambda handler function for the Context Engine API.

    :param event: API Gateway event containing the request data
    :param context: Lambda context
    :return: API Gateway response
    """
    try:
        # Parse the body from the event
        body = json.loads(event.get('body', '{}'))

        # Extract query and metadata from the body
        query = body.get('query')
        metadata = body.get('metadata', {})
        # Extract specific metadata fields
        business_id = metadata.get('business_id')
        region = metadata.get('region')
        # Log the incoming request
        logger.info(f"Received request: query={query}, business_id={business_id}, region={region}")
        # Validate input
        if not query or not business_id:
            return _create_response(400, "Missing required parameters: query and business_id")
        # Run the context engine
        result = engine.run(query=query, business_id=business_id, region=region)
        # Create and return the response
        return _create_response(200, "Success", result.model_dump())

    except Exception as e:
        logger.error(f"Error processing request: {str(e)}")
        return _create_response(500, f"Internal server error: {str(e)}")

def _create_response(status_code: int, message: str, data: Dict[str, Any] = None) -> Dict[str, Any]:
    """
    Helper function to create a standardized API response.

    :param status_code: HTTP status code
    :param message: Response message
    :param data: Optional data to include in the response
    :return: Formatted API Gateway response
    """
    body = Response(
        status="success" if status_code == 200 else "error",
        message=message,
        context=data
    )

    return {
        "statusCode": status_code,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": "*",  # Allow CORS for all origins
            "Access-Control-Allow-Credentials": True
        },
        "body": body.model_dump_json()
    }