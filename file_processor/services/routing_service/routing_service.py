import json

from file_processor.adapters.sqs_adapter import SQSAdapter
from file_processor.utils.logger import Logger


class RoutingService:
    def __init__(self, sqs_adapter: SQSAdapter, config: dict, logger: Logger):
        self.aws_adapter = sqs_adapter
        self.config = config
        self.logger = logger

    def route_file(self, event):
        try:
            s3_event = self._extract_s3_event(event)
            file_metadata = self._extract_metadata(s3_event)
            size_threshold = self.aws_adapter.get_file_size_threshold()

            if file_metadata['file_size'] > size_threshold:
                return self._process_large_file(file_metadata)
            else:
                return self._route_to_worker_queue(file_metadata)
        except Exception as e:
            self.logger.exception("Routing service failed due to an unexpected error.")
            return {"status": "Error", "message": str(e)}

    def _extract_s3_event(self, event):
        if "Records" not in event:
            raise ValueError("Invalid event format: No 'Records' key found.")
        sqs_record = event["Records"][0]
        return json.loads(sqs_record["body"])

    def _extract_metadata(self, s3_event):
        record = s3_event["Records"][0]
        bucket = record["s3"]["bucket"]["name"]
        s3_key = record["s3"]["object"]["key"]
        file_size = record["s3"]["object"]["size"]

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
            "s3_key": s3_key,
            "bucket": bucket,
            "file_size": file_size
        }

    def _process_large_file(self, file_metadata):
        self.logger.info(f"File size {file_metadata['file_size']} exceeds threshold. Sending to AWS Batch.")
        return self.submit_aws_batch_queue_job(file_metadata)

    def _route_to_worker_queue(self, file_metadata):
        data_type = file_metadata["data_type"].lower()
        if data_type in self.config["queues"]:
            self.logger.info(f"Routing file of type '{data_type}' to worker queue.")
            return self.aws_adapter.send_to_worker_queue(data_type, file_metadata)
        else:
            self.logger.warning(f"File type '{data_type}' not recognized for routing. File: {file_metadata['s3_key']}")
            return {"status": "Unprocessed", "message": "Unknown file type"}

    def submit_aws_batch_queue_job(self, file_metadata):
        try:
            # TODO: Replace with actual AWS Batch job submission logic
            self.logger.info(f"Submitting to AWS Batch: {file_metadata}")
            return {"status": "Sent to AWS Batch", "metadata": file_metadata}
        except Exception as e:
            self.logger.error(f"Failed to submit AWS Batch Job. Error: {str(e)}")
            return {"status": "Error", "message": str(e)}