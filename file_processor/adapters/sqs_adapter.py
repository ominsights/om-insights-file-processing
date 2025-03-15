import json
import boto3
from file_processor.om_core.utils.logging.logger import Logger


class SQSAdapter:
    def __init__(self, config: dict, logger: Logger):
        self.config = config
        self.logger = logger
        self.sqs_client = boto3.client('sqs')
        self.ssm_client = boto3.client('ssm')
        self.batch_client = boto3.client('batch')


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
            self.logger.warning(f"Failed to retrieve size threshold from SSM. Using default (10MB). Error: {str(e)}")
            return 10 * 1024 * 1024  # 10MB default

    def send_to_worker_queue(self, queue_name, file_metadata):
        queue_url = self.worker_queues.get(queue_name)
        if not queue_url:
            self.logger.error(f"No queue URL found for {queue_name}. Check routing_config.yaml and environment variables.")
            return {"status": "Error", "message": f"Unknown queue: {queue_name}"}

        try:
            response = self.sqs_client.send_message(
                QueueUrl=queue_url,
                MessageBody=json.dumps(file_metadata)
            )
            self.logger.info(f"Message sent to {queue_url}: {response['MessageId']}")
            return {"status": "Message sent", "queue": queue_url}
        except Exception as e:
            self.logger.error(f"Failed to send message to {queue_url}. Error: {str(e)}")
            return {"status": "Error", "message": str(e)}