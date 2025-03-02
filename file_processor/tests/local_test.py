import json
import os
import sys
import logging

# Add the project root directory to sys.path to resolve imports
project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.append(project_root)

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger()

# Now import the lambda handler
from file_processor.src.geo_region_lambda.main import lambda_handler

def main():
    """
    Run the geo_region_lambda handler locally with a simulated S3 event.
    """
    # Create a mock S3 event that would come from SQS
    mock_event = {
        "Records": [
            {
                "body": json.dumps({
                    "Records": [
                        {
                            "s3": {
                                "bucket": {
                                    "name": "test-bucket"
                                },
                                "object": {
                                    "key": "test-file.csv"
                                }
                            },
                            "eventName": "ObjectCreated:Put"
                        }
                    ]
                })
            }
        ]
    }
    
    # Mock context
    class MockContext:
        function_name = "local-test"
        memory_limit_in_mb = 128
        invoked_function_arn = "arn:aws:geo_region_lambda:local:123456789012:function:local-test"
        aws_request_id = "local-request-id"
        
    mock_context = MockContext()
    
    # Call the geo_region_lambda handler
    logger.info("Calling lambda_handler with mock event")
    result = lambda_handler(mock_event, mock_context)
    
    # Print the result
    logger.info(f"Lambda handler result: {json.dumps(result, indent=2)}")

if __name__ == "__main__":
    main()