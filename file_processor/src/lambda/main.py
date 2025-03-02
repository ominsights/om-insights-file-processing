import json
import boto3
import csv
import os
import logging
from typing import Dict, Any

# Configure logging
logger = logging.getLogger()
logger.setLevel(logging.INFO)

s3_client = boto3.client("s3")


def lambda_handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """
    Lambda function to process SQS messages triggered by S3 events.

    1. Prints the full SQS message received.
    2. Extracts the S3 bucket name and object key.
    3. Downloads the CSV file from S3.
    4. Reads and prints the first 5 lines of the CSV.

    Parameters:
    - event: The event data passed by SQS (contains S3 event details).
    - context: AWS Lambda context object.

    Returns:
    - JSON response confirming processing.
    """

    logger.info("🔹 **Received SQS Event:**")
    logger.info(json.dumps(event, indent=2))  # Print the full SQS message

    processed_count = 0
    error_count = 0

    # Extract S3 bucket & object key from SQS message
    for record in event.get("Records", []):
        local_file_path = None
        try:
            sqs_body = json.loads(record["body"])  # SQS message is a JSON string
            s3_event = sqs_body["Records"][0]  # Extract S3 event details
            bucket_name = s3_event["s3"]["bucket"]["name"]
            object_key = s3_event["s3"]["object"]["key"]

            logger.info(f"Processing file from Bucket: {bucket_name}, Key: {object_key}")
            
            # Validate file extension
            if not object_key.lower().endswith('.csv'):
                logger.warning(f"Skipping non-CSV file: {object_key}")
                continue

            # Download the file from S3
            local_file_path = f"/tmp/{os.path.basename(object_key)}"
            s3_client.download_file(bucket_name, object_key, local_file_path)
            logger.info(f"📥 Downloaded file to: {local_file_path}")

            # Read the first 5 lines of the CSV
            try:
                with open(local_file_path, "r", newline="", encoding="utf-8") as csvfile:
                    reader = csv.reader(csvfile)
                    logger.info("📊 First 5 lines of CSV:")
                    for i, row in enumerate(reader):
                        logger.info(f"Row {i+1}: {row}")
                        if i == 4:  # Stop after printing 5 rows
                            break
                
                # TODO: Add actual CSV processing logic here
                
                processed_count += 1
                
            except UnicodeDecodeError:
                # Try with a different encoding if UTF-8 fails
                logger.warning("UTF-8 encoding failed, trying with ISO-8859-1")
                with open(local_file_path, "r", newline="", encoding="ISO-8859-1") as csvfile:
                    reader = csv.reader(csvfile)
                    logger.info("📊 First 5 lines of CSV (ISO-8859-1 encoding):")
                    for i, row in enumerate(reader):
                        logger.info(f"Row {i+1}: {row}")
                        if i == 4:
                            break
                
                processed_count += 1

        except Exception as e:
            error_count += 1
            logger.error(f"Error processing message: {str(e)}", exc_info=True)
        
        finally:
            # Clean up the downloaded file
            if local_file_path and os.path.exists(local_file_path):
                try:
                    os.remove(local_file_path)
                    logger.info(f"Cleaned up temporary file: {local_file_path}")
                except Exception as e:
                    logger.warning(f"Failed to clean up file {local_file_path}: {str(e)}")

    return {
        "statusCode": 200,
        "body": json.dumps({
            "message": "Lambda processing complete",
            "processed_files": processed_count,
            "errors": error_count
        })
    }