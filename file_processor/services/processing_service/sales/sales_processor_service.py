import json
from file_processor.utils.logger import Logger
from file_processor.adapters.s3_adapter import S3Adapter
from file_processor.repository.dynamodb.dynamo_repository import DynamoRepository

class SalesProcessorService:
    """Service to process sales data from S3."""

    def __init__(self, s3_adapter: S3Adapter, dynamo_repository: DynamoRepository, logger: Logger):
        self.s3_adapter = s3_adapter
        self.repository = dynamo_repository
        self.logger = logger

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
            s3_info = event["Records"][0]["s3"]
            bucket_name = s3_info["bucket"]["name"]
            file_key = s3_info["object"]["key"]
            file_size = s3_info["object"]["size"]

            self.logger.info(f"📂 Processing file: s3://{bucket_name}/{file_key} (Size: {file_size} bytes)")

            # Retrieve the file content from S3
            file_content = self.s3_adapter.get_object(bucket_name, file_key)

            # Process the file content (implement your business logic here)
            processed_data = self._process_file_content(file_content)

            # Store the processed data in DynamoDB
            item = {
                'id': file_key,
                'bucket': bucket_name,
                'size': file_size,
                'processed_data': processed_data
            }
            self.repository.put_item(item)

            return {
                "status": "Success",
                "processed_files": 1,
                "errors": 0
            }
        except KeyError as e:
            self.logger.error(f"❌ Missing expected key in event: {e}")
            return {"status": "Error", "message": f"Missing key: {e}"}
        except Exception as e:
            self.logger.error(f"❌ Error processing file: {str(e)}")
            return {"status": "Error", "message": str(e)}

    def _process_file_content(self, file_content):
        """
        Process the file content. Implement your business logic here.
        
        Args:
            file_content: The content of the file retrieved from S3

        Returns:
            Processed data
        """
        # TODO: Implement your file processing logic here
        # This is a placeholder implementation
        return {"processed": True, "sample_data": file_content[:100]}