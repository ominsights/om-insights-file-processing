import boto3
import json
import os
import logging

from file_processor.utils.logger import Logger

# Initialize AWS Clients
s3_client = boto3.client('s3')
lambda_client = boto3.client('lambda')
ssm_client = boto3.client('ssm')
batch_client = boto3.client('batch')

# ✅ Use centralized logger
logger = Logger()

# SSM Parameter Paths
FILE_SIZE_THRESHOLD_PARAM = "/Om-insights/file-processing/size-threshold"
SSM_LAMBDA_PREFIX = "/Om-insights/lambda/"

# Default File Size Threshold (10MB)
DEFAULT_SIZE_THRESHOLD = 10 * 1024 * 1024  # 10MB


def get_file_size_threshold():
    """Fetch file size threshold from AWS SSM Parameter Store, fallback to default."""
    try:
        response = ssm_client.get_parameter(Name=FILE_SIZE_THRESHOLD_PARAM)
        return int(response['Parameter']['Value'])
    except Exception as e:
        logger.warning(f"Failed to retrieve size threshold from SSM. Using default (10MB). Error: {str(e)}")
        return DEFAULT_SIZE_THRESHOLD


def get_processing_lambda(data_type):
    """Fetch the correct processing Lambda from SSM Parameter Store."""
    try:
        param_name = f"{SSM_LAMBDA_PREFIX}{data_type}-processing"
        logger.info(f"Attempting to retrieve parameter: {param_name}")
        response = ssm_client.get_parameter(Name=param_name)
        return response['Parameter']['Value']
    except ssm_client.exceptions.ParameterNotFound:
        logger.error(f"Parameter not found: {param_name}")
        return None
    except Exception as e:
        logger.error(f"Failed to retrieve Lambda function for data type {data_type}. Error: {str(e)}")
        return None


def invoke_processing_lambda(lambda_function_name, event):
    """Invoke the respective processing Lambda asynchronously."""
    try:
        lambda_client.invoke(
            FunctionName=lambda_function_name,
            InvocationType='Event',  # Async execution
            Payload=json.dumps(event)
        )
        logger.info(f"Successfully triggered {lambda_function_name} for processing.")
        return {"status": "Processing initiated", "target_lambda": lambda_function_name}
    except Exception as e:
        logger.error(f"Failed to invoke processing Lambda {lambda_function_name}. Error: {str(e)}")
        return {"status": "Error", "message": str(e)}


def submit_aws_batch_job(file_metadata):
    """Submit a job to AWS Batch for large file processing."""
    try:
        response = batch_client.submit_job(
            jobName=f"process-{file_metadata['file_name']}",
            jobQueue="YOUR_BATCH_QUEUE_NAME",
            jobDefinition="YOUR_BATCH_JOB_DEFINITION",
            containerOverrides={
                "environment": [
                    {"name": "S3_BUCKET", "value": file_metadata["bucket"]},
                    {"name": "S3_KEY", "value": file_metadata["s3_key"]},
                    {"name": "DATA_TYPE", "value": file_metadata["data_type"]},
                    {"name": "COMPANY", "value": file_metadata["company"]}
                ]
            }
        )
        logger.info(f"Submitted AWS Batch Job: {response['jobId']}")
        return {"status": "Batch job submitted", "jobId": response['jobId']}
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
        # Print the entire event for debugging
        logger.info(f"Received event: {json.dumps(event, indent=2)}")

        # Extract S3 event from SQS message body
        if "Records" not in event:
            raise ValueError("Invalid event format: No 'Records' key found.")

        # Read first record (SQS message)
        sqs_record = event["Records"][0]

        # Decode the SQS body (contains the actual S3 event as a JSON string)
        s3_event = json.loads(sqs_record["body"])  # 🔥 FIXED: Extract nested S3 event

        # Extract actual S3 event details
        record = s3_event["Records"][0]  # 🔥 FIXED: Extract inner S3 event
        bucket = record["s3"]["bucket"]["name"]
        s3_key = record["s3"]["object"]["key"]
        file_size = record["s3"]["object"]["size"]

        logger.info(f"Received file: s3://{bucket}/{s3_key} (Size: {file_size} bytes)")

        # Extract metadata from S3 key
        file_metadata = extract_metadata(s3_key)
        file_metadata["bucket"] = bucket

        # Get file size threshold
        size_threshold = get_file_size_threshold()

        # Decide whether to trigger AWS Batch or Processing Lambda
        if file_size > size_threshold:
            logger.info(f"File size exceeds {size_threshold} bytes. Sending to AWS Batch.")
            return submit_aws_batch_job(file_metadata)
        else:
            # Fetch processing Lambda function name based on data type
            lambda_function_name = get_processing_lambda(file_metadata["data_type"])
            if lambda_function_name:
                return invoke_processing_lambda(lambda_function_name, event)
            else:
                error_message = f"No processing Lambda found for data type: {file_metadata['data_type']}"
                logger.error(error_message)
                # Check if the parameter exists in SSM
                ssm_param_name = f"{SSM_LAMBDA_PREFIX}{file_metadata['data_type']}-processing"
                try:
                    ssm_client.get_parameter(Name=ssm_param_name)
                    logger.info(f"Parameter {ssm_param_name} exists but couldn't be retrieved.")
                except ssm_client.exceptions.ParameterNotFound:
                    logger.error(f"Parameter {ssm_param_name} does not exist in SSM.")
                except Exception as e:
                    logger.error(f"Error checking parameter {ssm_param_name}: {str(e)}")
                return {"status": "Error", "message": error_message}

    except Exception as e:
        logger.exception("Routing Lambda failed due to an unexpected error.")
        return {"status": "Error", "message": str(e)}