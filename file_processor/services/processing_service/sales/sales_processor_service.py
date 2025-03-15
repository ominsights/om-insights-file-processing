import json
from file_processor.om_core.utils.data_formatters.data_formatter import DataFormatter
from file_processor.om_core.utils.logging.logger import Logger
from file_processor.adapters.s3_adapter import S3Adapter
from file_processor.repository.dynamodb.dynamo_repository import DynamoRepository
from datetime import datetime

class SalesProcessorService:
    """Service to process business data from S3."""

    def __init__(self, s3_adapter: S3Adapter, dynamo_repository: DynamoRepository, logger: Logger):
        self.s3_adapter = s3_adapter
        self.repository = dynamo_repository
        self.logger = logger

    def process_sales_data(self, sqs_body):
        """
        Processes business data received from SQS.

        Args:
            sqs_body (dict): Parsed JSON message from SQS.

        Returns:
            Dict: Processing result.
        """
        self.logger.info("🔹 **Processing Business Data from SQS Message**")
        self.logger.info(json.dumps(sqs_body, indent=2))  # Log event for debugging

        try:
            # ✅ Extract necessary fields from SQS message
            bucket_name = sqs_body.get("bucket")
            file_key = sqs_body.get("s3_key")
            file_size = sqs_body.get("file_size")
            business_id = sqs_body.get("company")
            business_region = sqs_body.get("business_region")
            subscription_type = sqs_body.get("subscription")
            dep_data_type = sqs_body.get("data_type")  # ✅ Sales, Inventory, Marketing, etc.
            event_time = sqs_body.get("event_time")  # ✅ Timestamp of event
            file_format_type = sqs_body.get("file_format")  # ✅ File format (csv, txt, pdf, etc.)

            # ✅ Validate required fields
            required_fields = [
                "bucket", "s3_key", "file_size", "company", "business_region", "subscription",
                "data_type", "event_time", "file_format"
            ]
            missing_keys = [key for key in required_fields if key not in sqs_body]
            if missing_keys:
                raise ValueError(f"❌ Missing required keys in SQS message: {missing_keys}")

            self.logger.info(f"📂 Processing {dep_data_type.upper()} data from: s3://{bucket_name}/{file_key} (Format: {file_format_type})")

            # ✅ Let DataFormatter handle file retrieval & processing
            structured_data = DataFormatter.process_file(
                bucket_name, file_key, file_format_type,dep_data_type, self.s3_adapter, self.logger
            )
            self.process_and_store_data(structured_data, dep_data_type, business_id, business_region, subscription_type)
            return {"status": "Success", "message": f"Processed {len(structured_data)} records"}

        except KeyError as e:
            self.logger.error(f"❌ Missing expected key in event: {e}")
            return {"status": "Error", "message": f"Missing key: {e}"}
        except Exception as e:
            self.logger.error(f"❌ Error processing {dep_data_type.upper()} data: {str(e)}")
            return {"status": "Error", "message": str(e)}

    def _convert_to_dynamodb_item(self, record: dict, business_id: str, business_region: str,
                                  subscription_type: str) -> dict:
        """Converts structured data into DynamoDB format."""
        return {
            "business_id": {"S": business_id},  # Partition Key using the actual business ID
            "upload_timestamp": {"S": f"{datetime.now().isoformat()}"},  # Sort Key (Date only)
            "business_region": {"S": business_region},
            "subscription_type": {"S": subscription_type},
            "product_id": {"S": record["product_id"]},
            "customer_id": {"S": record["customer_id"]},
            "category": {"S": record["category"]},
            "amount": {"N": str(record["amount"])},  # DynamoDB only supports stringified numbers
            "quantity": {"N": str(record["quantity"])},
            "date": {"S": record["date"]},
            "payment_method": {"S": record["payment_method"]}

        }


    def process_and_store_data(self, structured_data: list, dep_data_type: str, business_id: str, business_region:str, subscription_type:str):
        """
        Processes structured data & stores it in DynamoDB.

        Args:
            structured_data (list): The parsed sales data.
            dep_data_type (str): The department type (e.g., 'sales', 'inventory').
        """
        table_name = f"{dep_data_type}_table"
        self.repository.ensure_table_exists(table_name)
        for record in structured_data:
            dynamo_item = self._convert_to_dynamodb_item(record, business_id, business_region, subscription_type)
            self.repository.put_item(table_name, dynamo_item)

        self.logger.info(f"✅ Successfully processed and stored {len(structured_data)} records in {table_name}.")