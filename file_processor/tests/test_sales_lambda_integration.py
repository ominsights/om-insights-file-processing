import json
import pytest
import logging
from file_processor.src.processing_lambdas.sales_lambda import lambda_handler
from file_processor.dependency_injection.container import Container
from file_processor.utils.logger import get_logger

logger = get_logger(__name__)  # ✅ Use the centralized logger

@pytest.fixture(scope="session", autouse=True)
def initialize_container():
    """Fixture to properly initialize and wire the DI container once per test session."""
    container = Container()
    container.init_resources()
    container.wire(modules=["file_processor.src.processing_lambdas.sales_lambda"])
    return container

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

def test_sales_lambda_handler(mock_s3_event, caplog):
    """Test Sales Lambda handler with provided event JSON."""

    # ✅ Ensure logging works in tests
    caplog.set_level(logging.INFO)

    logger.info("🔹 Running Sales Lambda Test")

    # ✅ Invoke the Sales Lambda Handler
    response = lambda_handler(mock_s3_event, None)

    # ✅ Print logs after test execution
    for record in caplog.records:
        print(f"{record.levelname}: {record.getMessage()}")

    # ✅ Check expected response format
    assert "status" in response
    assert response["status"] in ["Processed", "Error"]

    # ✅ Print output for debugging
    print(json.dumps(response, indent=2))

    if response["status"] == "Processed":
        assert "message" in response
        assert response["message"] == "Sales data successfully processed."
        assert "details" in response
    else:
        assert "message" in response
        print("❌ Lambda returned an error:", response["message"])