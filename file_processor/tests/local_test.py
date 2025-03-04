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
from file_processor.src.routing_lambda.main_router_lambda import lambda_handler
from file_processor.dependency_injection.container import Container


def main():
    """
    Run the routing_lambda handler locally with a simulated S3 event.
    """
    # Create a mock S3 event that would come from SQS
    mock_event = {
        "Records": [
            {
                "body": json.dumps({
                    "Records": [
                        {
                            "eventVersion": "2.1",
                            "eventSource": "aws:s3",
                            "awsRegion": "us-east-1",
                            "eventTime": "2025-03-02T18:49:33.944Z",
                            "eventName": "ObjectCreated:Put",
                            "userIdentity": {
                                "principalId": "AWS:AIDAW5WU5E6SIAQ4CVSAW"
                            },
                            "requestParameters": {
                                "sourceIPAddress": "108.210.178.97"
                            },
                            "responseElements": {
                                "x-amz-request-id": "2C58GY7HP054BWW4",
                                "x-amz-id-2": "dpBeDesBzpCN50ZiEa+mSd6fM0At65VLQamZdawEDrXh8USZzeo5ySX+9rR99PnnLz4nQQTmIRsFTDgVJ/Ivs68NzYsd4CUy"
                            },
                            "s3": {
                                "s3SchemaVersion": "1.0",
                                "configurationId": "MWNjMzA5MDktOTY3Yy00NzRmLWFlZDUtNjBjZmUyMGUwYjUw",
                                "bucket": {
                                    "name": "omni-insights-file-uploads-dev",
                                    "ownerIdentity": {
                                        "principalId": "A14JTUOTL4UJNF"
                                    },
                                    "arn": "arn:aws:s3:::omni-insights-file-uploads-dev"
                                },
                                "object": {
                                    "key": "guntur/pro/grand_venkatesa/smb_sales_data.csv",
                                    "size": 30010,
                                    "eTag": "a1fce9707868e894598c52a343113f4e",
                                    "versionId": "hL8tAa7MbYL3IKhQnTS3TP0K.M5lvqw.",
                                    "sequencer": "0067C4A83DE579EF61"
                                }
                            }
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
        invoked_function_arn = "arn:aws:routing_lambda:local:123456789012:function:local-test"
        aws_request_id = "local-request-id"

    mock_context = MockContext()

    # ✅ Ensure the dependency injection container is initialized
    container = Container()
    container.init_resources()
    container.file_processor_service.override(container.file_processor_service())

    # Call the routing_lambda handler
    logger.info("Calling lambda_handler with mock event")
    result = lambda_handler(mock_event, mock_context)

    # Print the result
    logger.info(f"Lambda handler result: {json.dumps(result, indent=2)}")


if __name__ == "__main__":
    main()