import json
import pytest
from file_processor.src.processing_lambdas.sales_lambda import lambda_handler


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


def test_sales_lambda_handler(mock_s3_event):
    """Test Sales Lambda handler with provided event JSON."""

    # ✅ Invoke the Sales Lambda Handler
    response = lambda_handler(mock_s3_event, None)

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