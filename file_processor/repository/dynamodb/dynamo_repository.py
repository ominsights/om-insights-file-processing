import os
import time
from datetime import datetime

import boto3

from file_processor.utils.logging.logger import Logger


class DynamoRepository:
    """Repository class for data operations with DynamoDB."""

    def __init__(self,config: dict, logger: Logger):
        """Initialize the repository with a DynamoDB table."""
        dynamodb = boto3.resource("dynamodb")
        self.config = config
        self.table_name = os.environ.get("DYNAMODB_TABLE", "om-insights-file-metadata")
        self.table = dynamodb.Table(self.table_name)
        self.logger = logger
        logger.info(f"✅ Connected to DynamoDB Table: {self.table_name}")

    def save_metadata(self, business_id, file_id, region, subscription, status, s3_path):
        """
        Save file processing metadata in DynamoDB.

        Args:
            business_id (str): Unique business identifier.
            file_id (str): Unique file identifier.
            region (str): Region where the file was uploaded.
            subscription (str): Subscription tier (free, basic, pro).
            status (str): Processing status.
            s3_path (str): S3 path of the uploaded file.
        """
        try:
            timestamp = int(time.time())  # ✅ Convert to epoch time (integer)
            # Store processed timestamp in a human-readable format
            processed_timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")  # Format: YYYY-MM-DD HH:MM:SS
            item = {
                "business_id": business_id,  # ✅ Partition Key
                "file_id": file_id,  # ✅ Sort Key
                "region_tier": f"{region}#{subscription}",
                "status": status,
                "upload_timestamp": timestamp,  # ✅ Now stored as Number
                "processed_timestamp": processed_timestamp,
                "s3_path": s3_path
            }
            self.table.put_item(Item=item)
            self.logger.info(f"✅ Successfully stored metadata in DynamoDB: {item}")
        except Exception as e:
            self.logger.error(f"❌ Error saving metadata to DynamoDB: {str(e)}", exc_info=True)

    def get_metadata(self, business_id, file_id):
        """
        Retrieve file metadata from DynamoDB by business ID and file ID.

        Args:
            business_id (str): Unique business identifier.
            file_id (str): Unique file identifier.

        Returns:
            dict: Metadata of the processed file.
        """
        try:
            response = self.table.get_item(Key={"business_id": business_id, "file_id": file_id})
            return response.get("Item", {})
        except Exception as e:
            self.logger.error(f"❌ Error retrieving metadata from DynamoDB: {str(e)}", exc_info=True)
            return {}