import sys
import boto3
import json
import logging
import os
import yaml

lambda_client = boto3.client('lambda')
ssm_client = boto3.client('ssm')

# Add the project root directory to the sys.path to resolve the imports
project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.append(project_root)

# Load configuration
config_path = os.path.join(project_root, 'file_processor', 'config', 'lambda_config.yaml')
with open(config_path, 'r') as config_file:
    config = yaml.safe_load(config_file)

def get_processing_lambda(process_type):
    param_name = f"{config['ssm_parameter_prefix']}/{process_type}-processing"
    response = ssm_client.get_parameter(Name=param_name)
    return response['Parameter']['Value']

# Configure logging
logger = logging.getLogger()
logger.setLevel(logging.INFO)

def lambda_handler(event, context):
    try:
        file_size = event['Records'][0]['s3']['object']['size']
        file_key = event['Records'][0]['s3']['object']['key']
        file_type = file_key.split('.')[-1].lower()

        size_threshold_param = f"{config['ssm_parameter_prefix']}/file-processing/size-threshold"
        size_threshold = int(ssm_client.get_parameter(Name=size_threshold_param)['Parameter']['Value'])

        if file_size > size_threshold:
            logger.info(f"File size {file_size} exceeds threshold {size_threshold}. Sending to AWS Batch.")
            return {"status": "Sent to AWS Batch"}

        # Determine processing type based on file type
        if file_type in ["csv", "json"]:
            process_type = "sales"
        elif file_type in ["xml", "yaml"]:
            process_type = "inventory"
        else:
            process_type = "general"

        lambda_function_name = get_processing_lambda(process_type)

        logger.info(f"Invoking {process_type} processing lambda: {lambda_function_name}")

        # Invoke the Lambda asynchronously
        response = lambda_client.invoke(
            FunctionName=lambda_function_name,
            InvocationType='Event',
            Payload=json.dumps(event)
        )

        return {
            "status": "Processing initiated",
            "target_lambda": lambda_function_name,
            "file_type": file_type,
            "file_size": file_size
        }

    except Exception as e:
        logger.error(f"Error in lambda_handler: {str(e)}", exc_info=True)
        return {
            "status": "Error",
            "message": str(e)
        }

if __name__ == "__main__":
    # For local testing
    test_event = {
        "Records": [
            {
                "s3": {
                    "object": {
                        "key": "test_file.csv",
                        "size": 1000
                    }
                }
            }
        ]
    }
    print(json.dumps(lambda_handler(test_event, None), indent=2))