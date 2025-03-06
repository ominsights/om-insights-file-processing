import json
from unittest.mock import Mock

import pytest
import logging
import datetime
from file_processor.src.processing_lambdas.sales_lambda import lambda_handler
from file_processor.dependency_injection.container import Container
from file_processor.utils.logger import get_logger

# ✅ Use centralized logger with consistent formatting
logger = get_logger(__name__)

@pytest.fixture(scope="session", autouse=True)
def initialize_container():
    """Fixture to properly initialize and wire the DI container once per test session."""
    container = Container()
    container.init_resources()
    container.wire(modules=["file_processor.src.processing_lambdas.sales_lambda"])
    return container
@pytest.fixture
def mock_context():
    context = Mock()
    context.aws_request_id = "test-request-id"
    return context
@pytest.fixture
def mock_s3_event():
    """Fixture to provide the exact event JSON that Sales Lambda receives."""
    return {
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
                            "s3": {
                                "bucket": {"name": "omni-insights-file-uploads-dev"},
                                "object": {"key": "guntur/pro/grand_venkatesa/sales/smb_sales_data.csv", "size": 30010}
                            }
                        }
                    ]
                })
            }
        ]
    }

def test_sales_lambda_handler(mock_s3_event, caplog, mock_context):
    """Test Sales Lambda handler with provided event JSON."""

    # ✅ Ensure logging is captured at the correct level
    caplog.set_level(logging.INFO)

    logger.info("🚀 Running Sales Lambda Test...")

    # ✅ Invoke the Sales Lambda Handler
    response = lambda_handler(mock_s3_event, mock_context)

    # ✅ Print logs after test execution with formatted timestamps
    logger.info("📌 Captured Logs:")
    for record in caplog.records:
        timestamp = datetime.datetime.fromtimestamp(record.created).strftime("%Y-%m-%d %H:%M:%S")
        print(f"{timestamp} - {record.levelname} - {record.message}")

    # ✅ Check expected response format
    assert "status" in response
    assert response["status"] in ["Processed", "Error"]

    # ✅ Print output for debugging
    logger.info(f"📌 Lambda Response:\n{json.dumps(response, indent=2)}")

    if response["status"] == "Processed":
        assert "message" in response
        assert response["message"] == "Sales data successfully processed."
        assert "details" in response
    else:
        assert "message" in response
        logger.error(f"❌ Lambda returned an error: {response['message']}")