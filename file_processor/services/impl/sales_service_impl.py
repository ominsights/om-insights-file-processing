from datetime import datetime

from file_processor.model.file_metadata_dto import ProcessingContext
from file_processor.model.workers_model import SQSMessage
from file_processor.data_formatters.data_formatter import DataFormatter
from file_processor.services.worker_service.worker_service import WorkerService

from utils.adapters.s3_adapter import S3Adapter
from file_processor.repository.aoss.aoss_repository import AOSSRepository
from file_processor.repository.dynamodb.dynamo_repository import DynamoRepository
from utils.logging.logger import Logger

from file_processor.helpers.common.retry_helper import RetryHelper
from file_processor.helpers.worker.item_builder_helper import DynamoItemBuilder
from file_processor.helpers.worker.batch_writer_helper import DynamoBatchWriter
from file_processor.helpers.common.metadata_updater import MetadataUpdater

from utils.exceptions.exception_handler import ExceptionHandler
from utils.model.response import Response  # ✅ your DTO

logger = Logger()

class SalesServiceImpl(WorkerService):
    """Service to process worker data from S3 with DLQ-friendly centralized exception handling."""

    def __init__(self, s3_adapter: S3Adapter, dynamo_repository: DynamoRepository, aoss_repository: AOSSRepository, config: dict):
        self.s3_adapter = s3_adapter
        self.repository = dynamo_repository
        self.aoss_repository = aoss_repository
        self.config = config
        self.metadata_updater = MetadataUpdater(self.repository, config)
        self.data_formatter = DataFormatter(self.s3_adapter)
    def process_data(self, sqs_body: SQSMessage):
        """
        Processes worker data received from SQS.

        Args:
            sqs_body (SQSMessage): Validated SQS message using Pydantic.

        Returns:
            Dict: Processing result.
        """
        logger.info("🔹 **Processing Sales Data from SQS Message**")
        logger.info(sqs_body.dict())  # Log event for debugging
        try:
            context = ProcessingContext(**sqs_body.dict())

            logger.info(f"📂 Processing {context.data_type.upper()} data from: s3://{context.bucket_name}/{context.file_key} (Format: {context.file_format})")
            parsed_data = RetryHelper.retry(
                lambda: self.data_formatter.process_file(
                    context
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

            if context.file_format == "csv":
                # ✅ Structured → DynamoDB
                self.process_and_store_data(
                    structured_data=parsed_data,
                    context,
                    status=context.status
                )

            elif context.file_format == "txt":
                # ✅ Unstructured → OpenSearch (AOSS)
                logger.info("🔍 Indexing unstructured text data to AOSS...")
                indexed_created = self.aoss_repository.index_unstructured_data(parsed_data)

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
        #TODO: Update as disccsed to move DynamoItemBuilder just like how you didi for metadata_updater
        #TODO: Try to keep the arguments very minimal like a pydantic model only with execptions
        #TODO: Try to keep seprate name converntion like sales_builder, inven0try_bilder etc..
        total_records, failed_records = DynamoBatchWriter.write_batches(
            structured_data=structured_data,
            table_name=table_name,
            record_to_item_fn=lambda record: DynamoItemBuilder.sales_builder(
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
