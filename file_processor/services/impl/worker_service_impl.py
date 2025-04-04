from datetime import datetime

from file_processor.model.workers_model import SQSMessage
from file_processor.data_formatters.data_formatter import DataFormatter
from file_processor.services.worker_service.worker_service import WorkerService

from utils.adapters.s3_adapter import S3Adapter
from file_processor.repository.aoss.aoss_repository import AOSSRepository
from file_processor.repository.dynamodb.dynamo_repository import DynamoRepository
from utils.logging.logger import Logger

from file_processor.helpers.common.retry_helper import RetryHelper
from file_processor.helpers.sales.dynamo_item_builder import DynamoItemBuilder
from file_processor.helpers.sales.dynamo_batch_writer import DynamoBatchWriter
from file_processor.helpers.common.metadata_updater import MetadataUpdater

from utils.exceptions.exception_handler import ExceptionHandler
from utils.model.response import Response  # ✅ your DTO

logger = Logger()

class WorkerServiceImpl(WorkerService):
    """Service to process sales data from S3 with DLQ-friendly centralized exception handling."""

    def __init__(self, s3_adapter: S3Adapter, dynamo_repository: DynamoRepository, aoss_repository: AOSSRepository, config: dict):
        self.s3_adapter = s3_adapter
        self.repository = dynamo_repository
        self.aoss_repository = aoss_repository
        self.config = config
        self.metadata_updater = MetadataUpdater(self.repository, config)

    def process_sales_data(self, sqs_body: SQSMessage):
        logger.info("🔹 **Processing Sales Data from SQS Message**")
        logger.info(sqs_body.dict())

        try:
            bucket_name = sqs_body.bucket
            event_time = sqs_body.event_time
            file_key = sqs_body.s3_key
            file_format_type = sqs_body.file_format
            dep_data_type = sqs_body.data_type
            business_id = sqs_body.company
            business_region = sqs_body.business_region
            subscription_type = sqs_body.subscription
            status = sqs_body.status

            logger.info(f"📂 Processing {dep_data_type.upper()} data from: s3://{bucket_name}/{file_key} (Format: {file_format_type})")

            parsed_data = RetryHelper.retry(
                lambda: DataFormatter.process_file(
                    bucket_name, file_key, file_format_type, dep_data_type, subscription_type, self.s3_adapter
                ),
                "DataFormatter.process_file",
                max_attempts=2
            )

            if not parsed_data:
                logger.warning("⚠️ No data returned after parsing.")
                return Response(
                    status="Skipped",
                    message="No data found in file."
                ).dict()

            if file_format_type == "csv":
                self.process_and_store_data(
                    structured_data=parsed_data,
                    event_time=event_time,
                    dep_data_type=dep_data_type,
                    business_id=business_id,
                    business_region=business_region,
                    subscription_type=subscription_type,
                    status=status
                )

            elif file_format_type == "txt":
                logger.info("🔍 Indexing unstructured text data to AOSS...")
                self.aoss_repository.index_unstructured_data()

            return Response(
                status="Success",
                message="Processed and stored records."
            ).dict()

        except Exception as e:
            return ExceptionHandler.handle("process_sales_data", e)

    def process_and_store_data(self, structured_data, event_time, dep_data_type: str,
                               business_id: str, business_region: str,
                               subscription_type: str, status: str):
        table_name = f"{dep_data_type}_table"
        self.repository.ensure_table_exists(table_name)

        total_records, failed_records = DynamoBatchWriter.write_batches(
            structured_data=structured_data,
            table_name=table_name,
            record_to_item_fn=lambda record: DynamoItemBuilder.build(
                record, business_id, business_region, subscription_type, status
            ),
            repository=self.repository
        )

        final_status = "Processed" if failed_records == 0 else "Partially Processed"

        if isinstance(event_time, datetime):
            event_time = event_time.isoformat()

        self.metadata_updater.update_status_with_ids(business_id, event_time, final_status)

        logger.info(
            f"✅ Successfully stored {total_records - failed_records} records in {table_name}, {failed_records} failed."
        )
