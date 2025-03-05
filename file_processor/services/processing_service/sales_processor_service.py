import json
from file_processor.utils.logger import get_logger

# ✅ Use centralized logger
logger = get_logger(__name__)

class SalesProcessorService:
    """Service to process sales data from S3."""

    def __init__(self, s3_client, repository):
        self.s3_client = s3_client
        self.repository = repository

    def process_sales_data(self, event):
        """
        Process the SQS event containing S3 notifications.

        Args:
            event: The SQS event data

        Returns:
            Dict with processing results
        """
        logger.info("🔹 Received SQS Event", extra={"event": event})

        try:
            s3_info = event["s3"]
            bucket_name = s3_info["bucket"]["name"]
            file_key = s3_info["object"]["key"]
            file_size = s3_info["object"]["size"]

            logger.info(f"Processing file: s3://{bucket_name}/{file_key} (Size: {file_size} bytes)",
                        extra={"bucket": bucket_name, "file_key": file_key, "file_size": file_size})

            processed_count = 1
            error_count = 0

            return {
                "status": "Success",
                "processed_files": processed_count,
                "errors": error_count
            }
        except KeyError as e:
            logger.error("Missing expected key in event", extra={"error": str(e)})
            return {"status": "Error", "message": f"Missing key: {e}"}