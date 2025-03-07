import boto3
import json
import os
import yaml

from file_processor.utils.logger import Logger

# ✅ Load YAML Config
config_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'config', 'routing_config.yaml')

with open(config_path, "r") as config_file:
    CONFIG = yaml.safe_load(config_file)

# ✅ Initialize AWS Clients
sqs_client = boto3.client('sqs')
s3_client = boto3.client('s3')
ssm_client = boto3.client('ssm')
batch_client = boto3.client('batch')

# ✅ Use centralized logger
logger = Logger()

# ✅ Load SSM Parameter for File Size Threshold
FILE_SIZE_THRESHOLD_PARAM = CONFIG["file_processing"]["size_threshold_param"]
DEFAULT_SIZE_THRESHOLD = 10 * 1024 * 1024  # 10MB

# ✅ Load Worker Queue URLs from Environment Variables (Uppercase keys)
WORKER_QUEUES = {queue_name.lower(): os.getenv(f"{queue_name}_QUEUE_URL".upper()) for queue_name in
                             CONFIG["queues"].keys()}

def get_file_size_threshold():
    """Fetch file size threshold from AWS SSM Parameter Store, fallback to default."""
    try:
        response = ssm_client.get_parameter(Name=FILE_SIZE_THRESHOLD_PARAM)
        return int(response['Parameter']['Value'])
    except Exception as e:
        logger.warning(f"Failed to retrieve size threshold from SSM. Using default (10MB). Error: {str(e)}")
        return DEFAULT_SIZE_THRESHOLD


def send_to_worker_queue(queue_name, file_metadata):
    """Send message to the appropriate worker SQS queue."""
    queue_url = WORKER_QUEUES.get(queue_name)
    if not queue_url:
        logger.error(f"No queue URL found for {queue_name}. Check routing_config.yaml and environment variables.")
        return {"status": "Error", "message": f"Unknown queue: {queue_name}"}

    try:
        response = sqs_client.send_message(
            QueueUrl=queue_url,
            MessageBody=json.dumps(file_metadata)
        )
        logger.info(f"Message sent to {queue_url}: {response['MessageId']}")
        return {"status": "Message sent", "queue": queue_url}
    except Exception as e:
        logger.error(f"Failed to send message to {queue_url}. Error: {str(e)}")
        return {"status": "Error", "message": str(e)}


def submit_aws_batch_queue_job(file_metadata):
    """Submit a job to AWS Batch for large file processing."""
    try:
        # ✅ TODO: Replace with actual AWS Batch job submission logic
        logger.info(f"Submitting to AWS Batch: {file_metadata}")
        return {"status": "Sent to AWS Batch", "metadata": file_metadata}
    except Exception as e:
        logger.error(f"Failed to submit AWS Batch Job. Error: {str(e)}")
        return {"status": "Error", "message": str(e)}


def extract_metadata(s3_key):
    """Extract metadata from the S3 path."""
    parts = s3_key.split("/")
    if len(parts) < 4:
        raise ValueError("Invalid S3 path format. Expected: region/subscription/company/type/file.csv")

    region, subscription, company, data_type, file_name = parts[0], parts[1], parts[2], parts[3], parts[4]

    return {
        "region": region,
        "subscription": subscription,
        "company": company,
        "data_type": data_type,
        "file_name": file_name,
        "s3_key": s3_key
    }

@logger.inject_lambda_context(correlation_id_path=Logger.OM_CORRELATION_ID_PATH)
def lambda_handler(event, context):
    """Main Lambda function to route processing based on file metadata."""
    try:
        logger.info(f"Received event: {json.dumps(event, indent=2)}")

        if "Records" not in event:
            raise ValueError("Invalid event format: No 'Records' key found.")

        # Read first record (SQS message)
        sqs_record = event["Records"][0]

        # Decode the SQS body (contains the actual S3 event as a JSON string)
        s3_event = json.loads(sqs_record["body"])

        # Extract actual S3 event details
        record = s3_event["Records"][0]
        bucket = record["s3"]["bucket"]["name"]
        s3_key = record["s3"]["object"]["key"]
        file_size = record["s3"]["object"]["size"]

        logger.info(f"Processing file: s3://{bucket}/{s3_key} (Size: {file_size} bytes)")

        # Extract metadata from S3 key
        file_metadata = extract_metadata(s3_key)
        # Manually add missing fields
        file_metadata.update({
            "bucket": bucket,
            "file_size": file_size
        })

        # Get file size threshold
        size_threshold = get_file_size_threshold()

        # ✅ Decide Processing Path
        if file_size > size_threshold:
            logger.info(f"File size exceeds {size_threshold} bytes. Sending to AWS Batch.")
            return submit_aws_batch_queue_job(file_metadata)
        else:
            # ✅ Route to Worker Queue Based on File Type
            data_type = file_metadata["data_type"].lower()
            if data_type in WORKER_QUEUES:
                return send_to_worker_queue(data_type, file_metadata)
            else:
                logger.warning(f"File type not recognized: {s3_key}")
                return {"status": "Unprocessed", "message": "Unknown file type"}

    except Exception as e:
        logger.exception("Routing Lambda failed due to an unexpected error.")
        return {"status": "Error", "message": str(e)}