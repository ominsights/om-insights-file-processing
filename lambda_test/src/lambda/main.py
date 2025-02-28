import sys
import os

# Add the parent directory to the sys.path to resolve the imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lambda_test.dependency_injection.container import Container
import json
import logging

logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Initialize the container and service outside the handler
# to take advantage of Lambda's execution context reuse
container = Container()
service = container.service()

def lambda_handler(event, context):
    try:
        logger.info(f"Received event: {json.dumps(event)}")
        result = service.process()
        response = {
            "statusCode": 200,
            "body": json.dumps({"message": result})
        }
    except Exception as e:
        logger.error(f"Error processing request: {str(e)}")
        response = {
            "statusCode": 500,
            "body": json.dumps({"error": str(e)})
        }
    logger.info(f"Returning response: {json.dumps(response)}")
    return response

# Keep the main function for local testing
def main():
    result = service.process()
    print(result)

if __name__ == "__main__":
    main()