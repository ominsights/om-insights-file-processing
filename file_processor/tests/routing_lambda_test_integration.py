import json
import os
import sys
import logging
import yaml

from file_processor.utils.logger import get_logger

# ✅ Ensure sys.path includes the project root for module resolution
project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../.."))
if project_root not in sys.path:
    sys.path.append(project_root)

# ✅ Use centralized logger
logger = get_logger(__name__)

# ✅ Import the Lambda handler after setting sys.path
try:
    from file_processor.src.routing_lambda.main_router_lambda import lambda_handler
except ImportError as e:
    logger.error(f"Failed to import lambda_handler: {e}")
    sys.exit(1)

def load_config():
    """
    Load the Lambda configuration file safely.
    """
    try:
        config_path = os.path.join(project_root, 'file_processor', 'config', 'lambda_config.yaml')
        if not os.path.exists(config_path):
            logger.warning(f"Config file not found at {config_path}, using defaults.")
            return {}

        with open(config_path, 'r') as config_file:
            return yaml.safe_load(config_file)
    except Exception as e:
        logger.error(f"Error loading configuration: {e}")
        return {}

def main():
    """
    Run the routing_lambda handler locally with a simulated S3 event.
    """
    logger.info("🚀 Starting local execution of routing_lambda...")

    # ✅ Mock S3 event as it would come from SQS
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
                            "userIdentity": {"principalId": "AWS:AIDAW5WU5E6SIAQ4CVSAW"},
                            "requestParameters": {"sourceIPAddress": "108.210.178.97"},
                            "responseElements": {
                                "x-amz-request-id": "2C58GY7HP054BWW4",
                                "x-amz-id-2": "dpBeDesBzpCN50ZiEa+mSd6fM0At65VLQamZdawEDrXh8USZzeo5ySX+9rR99PnnLz4nQQTmIRsFTDgVJ/Ivs68NzYsd4CUy"
                            },
                            "s3": {
                                "s3SchemaVersion": "1.0",
                                "configurationId": "MWNjMzA5MDktOTY3Yy00NzRmLWFlZDUtNjBjZmUyMGUwYjUw",
                                "bucket": {
                                    "name": "omni-insights-file-uploads-dev",
                                    "ownerIdentity": {"principalId": "A14JTUOTL4UJNF"},
                                    "arn": "arn:aws:s3:::omni-insights-file-uploads-dev"
                                },
                                "object": {
                                    "key": "guntur/pro/grand_venkatesa/sales/smb_sales_data.csv",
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

    # ✅ Mock AWS Lambda Context
    class MockContext:
        function_name = "local-test"
        memory_limit_in_mb = 128
        invoked_function_arn = "arn:aws:routing_lambda:local:123456789012:function:local-test"
        aws_request_id = "local-request-id"

    mock_context = MockContext()

    # ✅ Load configuration
    config = load_config()

    # ✅ Call the routing_lambda handler
    logger.info("📡 Calling lambda_handler with mock event...")
    result = lambda_handler(mock_event, mock_context)

    # ✅ Print the result
    logger.info(f"📌 Lambda handler result:\n{json.dumps(result, indent=2)}")


if __name__ == "__main__":
    main()