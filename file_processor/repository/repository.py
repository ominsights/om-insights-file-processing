import boto3
import os
import logging
from datetime import datetime
from boto3.dynamodb.conditions import Key

logger = logging.getLogger()
logger.setLevel(logging.INFO)


class Repository:
    """Repository class for data operations with DynamoDB."""

    def __init__(self):
        """Initialize the repository with a DynamoDB table."""
        dynamodb = boto3.resource("dynamodb")
        self.table_name = os.environ.get("DYNAMODB_TABLE",
                                         "OmInsightsBaseInfraStack-FileProcessingMetadataDC82806F-OLX0TQGKYSDK")
        self.table = dynamodb.Table(self.table_name)
        logger.info(f"✅ Connected to DynamoDB Table: {self.table_name}")

    def save_metadata(self, file_name, region, subscription, status, s3_path):
        """
        Save file processing metadata in DynamoDB.

        Args:
            file_name (str): Name of the file.
            region (str): Region where the file was uploaded.
            subscription (str): Subscription tier (free, basic, pro).
            status (str): Processing status.
            s3_path (str): S3 path of the uploaded file.
        """
        try:
            timestamp = datetime.utcnow().isoformat()
            item = {
                "file_name": file_name,  # Changed from file_id to file_name to match the table's key schema
                "region_tier": f"{region}#{subscription}",
                "status": status,
                "upload_timestamp": timestamp,
                "processed_timestamp": timestamp,
                "s3_path": s3_path
            }
            self.table.put_item(Item=item)
            logger.info(f"✅ Successfully stored metadata in DynamoDB: {item}")
        except Exception as e:
            logger.error(f"❌ Error saving metadata to DynamoDB: {str(e)}", exc_info=True)

    def get_metadata(self, file_name):
        """
        Retrieve file metadata from DynamoDB by file name.

        Args:
            file_name (str): Name of the file.

        Returns:
            dict: Metadata of the processed file.
        """
        try:
            response = self.table.get_item(Key={"file_name": file_name})
            return response.get("Item", {})
        except Exception as e:
            logger.error(f"❌ Error retrieving metadata from DynamoDB: {str(e)}", exc_info=True)
            return {}