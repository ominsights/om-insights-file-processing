import json
from file_processor.utils.logger import get_logger


class SalesProcessorService:
    """Service to process sales data from S3."""

    def __init__(self, s3_client, repository):
        self.s3_client = s3_client
        self.repository = repository
        self.logger = get_logger(__name__)

    def process_sales_data(self, event):
        """
        Process the SQS event containing S3 notifications.

        Args:
            event: The SQS event data

        Returns:
            Dict with processing results
        """
        self.logger.info("🔹 **Received SQS Event:**")
        self.logger.info(json.dumps(event, indent=2))  # Print the full SQS message

        try:
            s3_info = event["s3"]
            bucket_name = s3_info["bucket"]["name"]
            file_key = s3_info["object"]["key"]
            file_size = s3_info["object"]["size"]

            self.logger.info(f"📂 Processing file: s3://{bucket_name}/{file_key} (Size: {file_size} bytes)")

            # Simulate processing (Modify to include actual business logic)
            processed_count = 1
            error_count = 0

            return {
                "status": "Success",
                "processed_files": processed_count,
                "errors": error_count
            }
        except KeyError as e:
            self.logger.error(f"❌ Missing expected key in event: {e}")
            return {"status": "Error", "message": f"Missing key: {e}"}