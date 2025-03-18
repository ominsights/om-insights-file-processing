import json
import os
import boto3
from datetime import datetime
from pydantic import ValidationError
from file_processor.adapters.sqs_adapter import SQSAdapter
from file_processor.om_core.utils.logging.logger import Logger
from file_processor.model.routing_model import SQSEvent, S3Event
from file_processor.om_core.utils.exceptions.error_handler import (
    InvalidS3EventException,
    MetadataExtractionException,
    QueueProcessingException,
    AWSBatchSubmissionException
)
from file_processor.repository.dynamodb.dynamo_repository import DynamoRepository


class RoutingService:
    def __init__(self,dynamo_repository: DynamoRepository, sqs_adapter: SQSAdapter, config: dict, logger: Logger):
        self.dynamo_repository = dynamo_repository
        self.aws_adapter = sqs_adapter
        self.config = config
        self.logger = logger

    def route_file(self, event):
        """Routes incoming file processing requests to the appropriate service."""
        file_metadata = None
        try:
            s3_event = self._extract_s3_event(event)
            file_metadata = self._extract_metadata(s3_event)
            size_threshold = self.aws_adapter.get_file_size_threshold()
            # ✅ Store metadata in DynamoDB
            self._store_metadata(file_metadata, self.config["dynamodb"]["routing_metadata"]["table_name"])
            if file_metadata['file_size'] > size_threshold:
                return self._process_large_file(file_metadata)
            else:
                return self._route_to_worker_queue(file_metadata)

        except (InvalidS3EventException, MetadataExtractionException) as e:
            self.logger.error({
                "error_type": type(e).__name__,
                "details": str(e),
                "event": event
            }, exc_info=True)
            # Update status to "Failed" if metadata is available
            if file_metadata:
                self.update_metadata_status(file_metadata, "Failed")
            return {"status": "Error", "error_type": type(e).__name__, "details": str(e)}

        except (QueueProcessingException, AWSBatchSubmissionException) as e:
            self.logger.error({
                "error_type": type(e).__name__,
                "details": str(e),
                "event": event
            }, exc_info=True)
            # Status is already updated in the specific exception handlers
            return {"status": "Error", "error_type": type(e).__name__, "details": str(e)}

        except Exception as e:
            self.logger.exception({
                "error_type": "UnexpectedError",
                "message": str(e),
                "event": event
            })
            # Update status to "Failed" if metadata is available
            if file_metadata:
                self.update_metadata_status(file_metadata, "Failed")
            return {"status": "Error", "error_type": "UnexpectedError", "details": str(e)}

    def _extract_s3_event(self, event):
        """Extracts S3 event data from the incoming SQS event and validates it with Pydantic."""
        try:
            # ✅ Parse SQS event and extract the first message body
            sqs_event = SQSEvent.parse_obj(event)
            s3_event_data = json.loads(sqs_event.Records[0].body)

            # ✅ Parse extracted S3 event body
            s3_event = S3Event.parse_obj(s3_event_data)

            return s3_event

        except ValidationError as e:
            raise InvalidS3EventException(
                f"Event validation failed: {str(e)}",
                error_code="S3_EVENT_VALIDATION_ERROR"
            )

        except json.JSONDecodeError as e:
            raise InvalidS3EventException(
                f"Failed to decode S3 event JSON: {str(e)}",
                error_code="S3_JSON_DECODE_ERROR"
            )

    def _extract_metadata(self, s3_event: S3Event):
        """Extracts file metadata using Pydantic model."""
        record = s3_event.Records[0]  # ✅ Access first S3 event record

        # ✅ Extract bucket and object details using Pydantic dot notation
        bucket = record.s3.bucket.name
        s3_key = record.s3.object.key
        file_size = record.s3.object.size
        event_time = record.eventTime
        # ✅ Convert event_time (datetime) to an ISO 8601 string format
        if isinstance(event_time, datetime):
            event_time = event_time.isoformat()
        # ✅ Extract metadata from the file path
        parts = s3_key.split("/")
        if len(parts) < 5:
            raise MetadataExtractionException(
                f"Invalid S3 path format: {s3_key}",
                s3_key=s3_key,
                error_code="S3_PATH_FORMAT_ERROR"
            )

        business_region, subscription, company, data_type, file_name = parts[0], parts[1], parts[2], parts[3], parts[4]

        # ✅ Extract file format from file extension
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
            "status": "Received"  # ✅ Initial status for tracking
        }
    def _store_metadata(self, metadata, table_name):
        """Stores incoming file metadata in the DynamoDB 'router_metadata' table."""
        try:
            # ✅ Extract date (YYYY-MM-DD) from event_time
            event_time = metadata["event_time"]
            upload_timestamp = event_time # Extract YYYY-MM-DD

            item = {
                "business_id": {"S": metadata["company"]},  # ✅ Partition Key
                "upload_timestamp": {"S": upload_timestamp},  # ✅ Sort Key (Extracted Date)
                "data_type": {"S": metadata["data_type"]},  # ✅ String
                "business_region": {"S": metadata["business_region"]},  # ✅ String
                "subscription": {"S": metadata["subscription"]},  # ✅ String
                "file_name": {"S": metadata["file_name"]},  # ✅ String
                "file_size": {"N": str(metadata["file_size"])},  # ✅ Number (Converted to String)
                "file_format": {"S": metadata["file_format"]},  # ✅ String
                "s3_key": {"S": metadata["s3_key"]},  # ✅ String
                "bucket": {"S": metadata["bucket"]},  # ✅ String
                "status": {"S": metadata["status"]}  # ✅ String
            }

            self.dynamo_repository.put_item(table_name, item)
            self.logger.info(f"✅ Metadata stored successfully for {metadata['file_name']}")

        except Exception as e:
            self.logger.error(f"❌ Failed to store metadata in DynamoDB: {str(e)}", exc_info=True)

    def _process_large_file(self, file_metadata):
        """Handles large file processing by submitting to AWS Batch."""
        try:
            self.logger.info(f"File size {file_metadata['file_size']} exceeds threshold. Sending to AWS Batch.")
            result = self.submit_aws_batch_queue_job(file_metadata)
            # Update status to "BatchProcessing" after successful submission
            self.update_metadata_status(file_metadata, "BatchProcessing")
            return result
        except AWSBatchSubmissionException as e:
            # Update status to "Failed" if batch submission fails
            self.update_metadata_status(file_metadata, "Failed")
            raise

    def _route_to_worker_queue(self, file_metadata):
        """Routes the file to the appropriate worker queue based on data type."""
        try:
            data_type = file_metadata["data_type"].lower()
            if data_type in self.config["queues"]:
                self.logger.info(f"Routing file of type '{data_type}' to worker queue.")
                result = self.aws_adapter.send_to_worker_queue(data_type, file_metadata)
                # Update status to "Queued" after successful routing
                self.update_metadata_status(file_metadata, "Routed")
                return result
            else:
                # Update status to "Failed" for unrecognized file type
                self.update_metadata_status(file_metadata, "Failed")
                raise QueueProcessingException(
                    f"Unrecognized file type: {file_metadata['s3_key']}",
                    file_name=file_metadata["file_name"],
                    s3_key=file_metadata["s3_key"],
                    error_code="UNKNOWN_FILE_TYPE"
                )

        except Exception as e:
            # Update status to "Failed" if routing fails
            self.update_metadata_status(file_metadata, "Failed")
            raise QueueProcessingException(
                f"Failed to route file to queue: {str(e)}",
                file_name=file_metadata["file_name"],
                s3_key=file_metadata["s3_key"],
                error_code="QUEUE_ROUTING_FAILURE"
            )

    def submit_aws_batch_queue_job(self, file_metadata):
        """Submits a job to AWS Batch."""
        try:
            self.logger.info(f"Submitting to AWS Batch: {file_metadata}")
            # Your AWS Batch submission logic here
            return {"status": "Sent to AWS Batch", "metadata": file_metadata}
        except Exception as e:
            # Update status to "Failed" if batch submission fails
            self.update_metadata_status(file_metadata, "Failed")
            raise AWSBatchSubmissionException(
                f"Failed to submit AWS Batch job: {str(e)}",
                file_name=file_metadata["file_name"],
                s3_key=file_metadata["s3_key"],
                error_code="AWS_BATCH_SUBMISSION_ERROR"
            )

    def update_metadata_status(self, file_metadata, new_status):
        """
        Updates the status of a file metadata entry in the DynamoDB table.

        Args:
            file_metadata (dict): The file metadata containing business_id and event_time
            new_status (str): The new status to set
        """
        try:
            table_name = self.config["dynamodb"]["routing_metadata"]["table_name"]
            business_id = file_metadata["company"]
            event_time = file_metadata["event_time"]

            self.dynamo_repository.update_metadata_status(
                business_id=business_id,
                event_time=event_time,
                new_status=new_status,
                table_name=table_name
            )
            self.logger.info(f"✅ Updated status to '{new_status}' for file: {file_metadata['file_name']}")
        except Exception as e:
            self.logger.error(
                f"❌ Failed to update status to '{new_status}' for file: {file_metadata['file_name']}: {str(e)}",
                exc_info=True)