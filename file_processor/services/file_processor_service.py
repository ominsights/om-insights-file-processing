import json
import csv
import os
import logging
from typing import Dict, Any
from file_processor.repository.repository import Repository

# Configure logging
logger = logging.getLogger()
logger.setLevel(logging.INFO)

class FileProcessorService:
    """Service for processing files from S3 triggered by SQS events."""

    def __init__(self, s3_client, repository: Repository):
        """
        Initialize the FileProcessorService.

        Args:
            s3_client: Boto3 S3 client
            repository: Repository for data operations
        """
        self.s3_client = s3_client
        self.repository = repository

    def process_event(self, event: Dict[str, Any]) -> Dict[str, Any]:
        """
        Process the SQS event containing S3 notifications.

        Args:
            event: The SQS event data

        Returns:
            Dict with processing results
        """
        logger.info("🔹 **Received SQS Event:**")
        logger.info(json.dumps(event, indent=2))  # Print the full SQS message

        processed_count = 0
        error_count = 0

        for record in event.get("Records", []):
            result = self._process_record(record)
            if result["success"]:
                processed_count += 1
            else:
                error_count += 1

        return {
            "statusCode": 200,
            "body": json.dumps({
                "message": "Lambda processing complete",
                "processed_files": processed_count,
                "errors": error_count
            })
        }

    def _process_record(self, record: Dict[str, Any]) -> Dict[str, Any]:
        """
        Process a single SQS record.

        Args:
            record: The SQS record to process

        Returns:
            Dict with processing result
        """
        local_file_path = None
        try:
            sqs_body = json.loads(record["body"])  # SQS message is a JSON string
            s3_event = sqs_body["Records"][0]  # Extract S3 event details
            bucket_name = s3_event["s3"]["bucket"]["name"]
            object_key = s3_event["s3"]["object"]["key"]

            logger.info(f"Processing file from Bucket: {bucket_name}, Key: {object_key}")

            # Extract region, subscription, and business ID from S3 path
            parts = object_key.split("/")
            if len(parts) < 4:
                logger.warning(f"Skipping file with unexpected path structure: {object_key}")
                return {"success": False, "error": "Invalid file path structure"}

            region, subscription, business_id, file_name = parts[:4]
            # Validate file extension (only process CSV for now)
            if not object_key.lower().endswith('.csv'):
                logger.warning(f"Skipping non-CSV file: {object_key}")
                return {"success": True, "skipped": True}

            # Download the file from S3
            local_file_path = f"/tmp/{os.path.basename(object_key)}"
            self.s3_client.download_file(bucket_name, object_key, local_file_path)
            logger.info(f"📥 Downloaded file to: {local_file_path}")

            # Process the CSV file
            self._process_csv_file(local_file_path)

            # ✅ Store metadata in DynamoDB
            s3_path = f"s3://{bucket_name}/{object_key}"
            self.repository.save_metadata(business_id, file_name, region, subscription, "Processed", s3_path)

            return {"success": True}

        except Exception as e:
            logger.error(f"Error processing message: {str(e)}", exc_info=True)
            return {"success": False, "error": str(e)}

        finally:
            # Clean up the downloaded file
            if local_file_path and os.path.exists(local_file_path):
                try:
                    os.remove(local_file_path)
                    logger.info(f"Cleaned up temporary file: {local_file_path}")
                except Exception as e:
                    logger.warning(f"Failed to clean up file {local_file_path}: {str(e)}")

    def _process_csv_file(self, file_path: str) -> None:
        """
        Process a CSV file.

        Args:
            file_path: Path to the CSV file
        """
        try:
            with open(file_path, "r", newline="", encoding="utf-8") as csvfile:
                reader = csv.reader(csvfile)
                logger.info("📊 First 5 lines of CSV:")
                for i, row in enumerate(reader):
                    logger.info(f"Row {i + 1}: {row}")
                    if i == 4:  # Stop after printing 5 rows
                        break
        except UnicodeDecodeError:
            logger.warning("UTF-8 encoding failed, trying with ISO-8859-1")
            with open(file_path, "r", newline="", encoding="ISO-8859-1") as csvfile:
                reader = csv.reader(csvfile)
                logger.info("📊 First 5 lines of CSV (ISO-8859-1 encoding):")
                for i, row in enumerate(reader):
                    logger.info(f"Row {i + 1}: {row}")
                    if i == 4:
                        break