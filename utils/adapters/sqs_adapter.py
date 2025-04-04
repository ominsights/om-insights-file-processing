import json
import boto3
from utils.logging.logger import Logger

logger = Logger()

class SQSAdapter:
    def __init__(self, config: dict, sqs_client, ssm_client, batch_client ):
        self.config = config
        self.sqs_client = sqs_client
        self.ssm_client = ssm_client
        self.batch_client = batch_client


        # Explicitly get queue URLs from config
        self.worker_queues = {
            queue_name.lower(): queue_info["url"]
            for queue_name, queue_info in config["queues"].items()
        }

    def get_file_size_threshold(self):
        try:
            response = self.ssm_client.get_parameter(Name=self.config["file_processing"]["size_threshold_param"])
            return int(response['Parameter']['Value'])
        except Exception as e:
            logger.warning(f"Failed to retrieve size threshold from SSM. Using default (10MB). Error: {str(e)}")
            return 10 * 1024 * 1024  # 10MB default

    def send_to_worker_queue(self, queue_name, file_metadata):
        queue_url = self.worker_queues.get(queue_name)
        if not queue_url:
            logger.error(f"No queue URL found for {queue_name}. Check routing_config.yaml and environment variables.")
            return {"status": "Error", "message": f"Unknown queue: {queue_name}"}

        try:
            response = self.sqs_client.send_message(
                QueueUrl=queue_url,
                MessageBody=json.dumps(file_metadata)
            )
            logger.info(f"Message sent to {queue_url}: {response['MessageId']}")
            return {"status": "Message sent", "queue": queue_url}
        except Exception as e:
            logger.error(f"Failed to send message to {queue_url}. Error: {str(e)}")
            return {"status": "Error", "message": str(e)}