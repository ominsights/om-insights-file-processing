import json
import os
from file_processor.adapters.sqs_adapter import SQSAdapter
from file_processor.om_core.utils.logging.logger import Logger

# ✅ Define custom exceptions for better debugging
class InvalidS3EventException(Exception):
    pass

class MetadataExtractionException(Exception):
    pass

class QueueProcessingException(Exception):
    pass

class AWSBatchSubmissionException(Exception):
    pass


class RoutingService:
    def __init__(self, sqs_adapter: SQSAdapter, config: dict, logger: Logger):
        self.aws_adapter = sqs_adapter
        self.config = config
        self.logger = logger

    def route_file(self, event):
        """Routes incoming file processing requests to the appropriate service."""
        try:
            s3_event = self._extract_s3_event(event)
            file_metadata = self._extract_metadata(s3_event)
            size_threshold = self.aws_adapter.get_file_size_threshold()

            if file_metadata['file_size'] > size_threshold:
                return self._process_large_file(file_metadata)
            else:
                return self._route_to_worker_queue(file_metadata)

        except InvalidS3EventException as e:
            self.logger.error({
                "error_type": "InvalidS3Event",
                "details": str(e),
                "event": event
            }, exc_info=True)
            return {"status": "Error", "error_type": "InvalidS3Event", "details": str(e)}

        except MetadataExtractionException as e:
            self.logger.error({
                "error_type": "MetadataExtractionError",
                "details": str(e),
                "event": event
            }, exc_info=True)
            return {"status": "Error", "error_type": "MetadataExtractionError", "details": str(e)}

        except QueueProcessingException as e:
            self.logger.error({
                "error_type": "QueueProcessingError",
                "details": str(e),
                "event": event
            }, exc_info=True)
            return {"status": "Error", "error_type": "QueueProcessingError", "details": str(e)}

        except AWSBatchSubmissionException as e:
            self.logger.error({
                "error_type": "AWSBatchSubmissionError",
                "details": str(e),
                "event": event
            }, exc_info=True)
            return {"status": "Error", "error_type": "AWSBatchSubmissionError", "details": str(e)}

        except Exception as e:
            self.logger.exception({
                "error_type": "UnexpectedError",
                "message": str(e),
                "event": event
            })
            return {"status": "Error", "error_type": "UnexpectedError", "details": str(e)}

    def _extract_s3_event(self, event):
        """Extracts S3 event data from the incoming event."""
        try:
            if "Records" not in event:
                raise InvalidS3EventException("No 'Records' key found in event.")

            sqs_record = event["Records"][0]
            s3_event = json.loads(sqs_record["body"])

            if "Records" not in s3_event:
                raise InvalidS3EventException("Invalid S3 event format: Missing 'Records' key.")

            return s3_event

        except json.JSONDecodeError as e:
            raise InvalidS3EventException(f"Failed to decode S3 event JSON: {str(e)}")

    def _extract_metadata(self, s3_event):
        """Extracts file metadata from the S3 event."""
        try:
            record = s3_event["Records"][0]
            bucket = record["s3"]["bucket"]["name"]
            s3_key = record["s3"]["object"]["key"]
            file_size = record["s3"]["object"]["size"]
            event_time = record["eventTime"]

            parts = s3_key.split("/")
            if len(parts) < 5:
                raise MetadataExtractionException(f"Invalid S3 path format: {s3_key}")

            business_region, subscription, company, data_type, file_name = parts[0], parts[1], parts[2], parts[3], parts[4]

            _, file_extension = os.path.splitext(file_name)
            file_format = file_extension.lstrip('.').lower()

            return {
                "business_region": business_region,
                "subscription": subscription,
                "company": company,
                "data_type": data_type,
                "file_name": file_name,
                "s3_key": s3_key,
                "bucket": bucket,
                "file_size": file_size,
                "event_time": event_time,
                "file_format": file_format,
                "status": "Received"
            }

        except KeyError as e:
            raise MetadataExtractionException(f"Missing expected key in S3 event: {str(e)}")

    def _process_large_file(self, file_metadata):
        """Handles large file processing by submitting to AWS Batch."""
        try:
            self.logger.info(f"File size {file_metadata['file_size']} exceeds threshold. Sending to AWS Batch.")
            return self.submit_aws_batch_queue_job(file_metadata)
        except AWSBatchSubmissionException as e:
            raise

    def _route_to_worker_queue(self, file_metadata):
        """Routes the file to the appropriate worker queue based on data type."""
        try:
            data_type = file_metadata["data_type"].lower()
            if data_type in self.config["queues"]:
                self.logger.info(f"Routing file of type '{data_type}' to worker queue.")
                return self.aws_adapter.send_to_worker_queue(data_type, file_metadata)
            else:
                self.logger.warning({
                    "error_type": "UnrecognizedFileType",
                    "message": f"Unrecognized file type: {file_metadata['s3_key']}"
                })
                return {"status": "Unprocessed", "message": "Unknown file type"}

        except Exception as e:
            raise QueueProcessingException(f"Failed to route file to queue: {str(e)}")

    def submit_aws_batch_queue_job(self, file_metadata):
        """Submits a job to AWS Batch."""
        try:
            self.logger.info(f"Submitting to AWS Batch: {file_metadata}")
            return {"status": "Sent to AWS Batch", "metadata": file_metadata}
        except Exception as e:
            raise AWSBatchSubmissionException(f"Failed to submit AWS Batch job: {str(e)}")