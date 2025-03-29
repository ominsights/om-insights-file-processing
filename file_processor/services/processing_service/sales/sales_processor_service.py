import time
import typing
import re
from spacy.lang.en.stop_words import STOP_WORDS as SPACY_STOPWORDS
from botocore.exceptions import BotoCoreError, ClientError
from file_processor.model.workers_model import SQSMessage
from file_processor.data_formatters.data_formatter import DataFormatter
from utils.adapters.s3_adapter import S3Adapter
from file_processor.repository.aoss.aoss_repository import AOSSRepository
from file_processor.repository.dynamodb.dynamo_repository import DynamoRepository
from datetime import datetime
from utils.logging.logger import Logger
logger = Logger()  # Logger instance for logging
class SalesProcessorService:
    """Service to process sales data from S3 with enhanced exception handling."""

    def __init__(self, s3_adapter: S3Adapter, dynamo_repository: DynamoRepository,aoss_repository: AOSSRepository,config: dict):
        self.s3_adapter = s3_adapter
        self.repository = dynamo_repository
        self.aoss_repository = aoss_repository
        self.config = config

    def process_sales_data(self, sqs_body: SQSMessage):
        """
        Processes sales data received from SQS.

        Args:
            sqs_body (SQSMessage): Validated SQS message using Pydantic.

        Returns:
            Dict: Processing result.
        """
        logger.info("🔹 **Processing Sales Data from SQS Message**")
        logger.info(sqs_body.dict())  # Log event for debugging

        try:
            # ✅ Extract necessary fields (No validation needed, already ensured by Pydantic)
            bucket_name = sqs_body.bucket
            event_time = sqs_body.event_time  # Log event time for debugging
            file_key = sqs_body.s3_key
            file_format_type = sqs_body.file_format #csv, txt etc
            dep_data_type = sqs_body.data_type #sales, inventory, etc
            business_id = sqs_body.company #Company name(grand venkatesa etc)
            business_region = sqs_body.business_region #Business region (guntur, hyd etc)
            subscription_type = sqs_body.subscription   #pro, free etc
            status = sqs_body.status
            logger.info(f"📂 Processing {dep_data_type.upper()} data from: s3://{bucket_name}/{file_key} (Format: {file_format_type})")

            # ✅ Run DataFormatter for both types
            parsed_data = self._retry_operation(
                lambda: DataFormatter.process_file(
                    bucket_name, file_key, file_format_type, dep_data_type, subscription_type, self.s3_adapter
                ),
                "DataFormatter.process_file",
                max_attempts=2
            )

            if not parsed_data:
                logger.warning("⚠️ No data returned after parsing.")
                return {"status": "Skipped", "message": "No data found in file."}

            # ✅ Enhanced Keyword Extraction (Generic & Filter-Friendly)
            merged = {
                "entities": set(),
                "locations": set(),
                "dates": set(),
                "numbers": set(),
                "keywords": set()
            }
            ranked_keywords = []
            all_keywords = set()
            seen_lower = set()

            CUSTOM_NOISE = {
                "lol", "grate", "deliveryyyy", "teeeaamm", "sometymss", "okies", "wrongg",
                "dat", "check", "alert", "note", "test", "self", "entry", "random"
            }
            BASE_NOISE = SPACY_STOPWORDS.union(CUSTOM_NOISE)

            def is_noise(token: str) -> bool:
                t = token.lower()
                return (
                        t in BASE_NOISE or
                        len(t) < 3 or
                        re.search(r"(.)\1{2,}", t) or
                        re.fullmatch(r"\d+", t)
                )

            useful_ner_labels = {
                "ORG": ("entities", 0.9),
                "PERSON": ("entities", 0.9),
                "PRODUCT": ("entities", 0.9),
                "GPE": ("locations", 0.85),
                "DATE": ("dates", 0.8),
                "CARDINAL": ("numbers", 0.6),
                "MONEY": ("numbers", 0.7)
            }

            useful_pos_tags = {
                "NOUN": ("keywords", 0.6),
                "PROPN": ("keywords", 0.7),
                "NUM": ("numbers", 0.5)
            }

            # From NER
            for ent in parsed_data.get("spacy_batches", {}).get("merged_named_entities", []):
                label = ent.get("label", "").upper()
                text = ent.get("text", "").strip()
                if not text or label not in useful_ner_labels:
                    continue
                normalized = re.sub(r"[^\w\s]", "", text).lower()
                if normalized in seen_lower or is_noise(normalized):
                    continue
                seen_lower.add(normalized)
                group, score = useful_ner_labels[label]
                merged[group].add(text)
                ranked_keywords.append({"keyword": text, "score": score})
                all_keywords.add(text)

            # From POS
            for token in parsed_data.get("spacy_batches", {}).get("spacy_batches", [])[0].get("pos_tags", []):
                pos = token.get("pos", "").upper()
                word = token.get("word", "").strip()
                if not word or pos not in useful_pos_tags:
                    continue
                normalized = re.sub(r"[^\w\s]", "", word).lower()
                if normalized in seen_lower or is_noise(normalized):
                    continue
                seen_lower.add(normalized)
                group, score = useful_pos_tags[pos]
                merged[group].add(word)
                ranked_keywords.append({"keyword": word, "score": score})
                all_keywords.add(word)

            # Final compiled metadata
            indexed_metadata = {
                "entities": sorted(merged["entities"]),
                "locations": sorted(merged["locations"]),
                "dates": sorted(merged["dates"]),
                "numbers": sorted(merged["numbers"]),
                "keywords": sorted(merged["keywords"]),
                "all": sorted(all_keywords),
                "ranked_keywords": sorted(ranked_keywords, key=lambda x: -x["score"])
            }

            # Attach to parsed_data for indexing
            parsed_data["indexed_metadata"] = indexed_metadata

            # ✅ Cleanup: remove heavy NLP internals (optional but smart)
            if "spacy_batches" in parsed_data:
                parsed_data["spacy_batches"].pop("merged_named_entities", None)
                if parsed_data["spacy_batches"].get("spacy_batches"):
                    parsed_data["spacy_batches"]["spacy_batches"][0].pop("pos_tags", None)
                    parsed_data["spacy_batches"]["spacy_batches"][0].pop("named_entities",None)  # ⬅️ Remove named_entities
            logger.info(f"🔍 Indexed metadata extracted with {len(all_keywords)} total keywords.")
            if file_format_type == "csv":
                # ✅ Structured → DynamoDB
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
                # ✅ Unstructured → OpenSearch (AOSS)
                logger.info("🔍 Indexing unstructured text data to AOSS...")
                indexed_created = self.aoss_repository.index_unstructured_data()

            return {"status": "Success", "message": "Processed and stored records."}

        except ValueError as ve:
            logger.error(f"⚠️ Validation Error: {str(ve)}")
        except (BotoCoreError, ClientError) as aws_error:
            logger.error(f"❌ AWS Error: {str(aws_error)}")
        except Exception as e:
            logger.error(f"❌ Unexpected Error: {str(e)}", exc_info=True)

        return {"status": "Error", "message": "Failed to process sales data"}

    def _convert_to_dynamodb_item(self, record: dict, business_id: str, business_region: str, subscription_type: str,
                                  status: str = "pending") -> dict:
        """Converts structured data into DynamoDB format with status."""

        return {
            "business_id": {"S": business_id},
            "upload_timestamp": {"S": datetime.now().isoformat()},
            "business_region": {"S": business_region},
            "subscription_type": {"S": subscription_type},
            "Product": {"S": str(record["Product"]) if "Product" in record else "N/A"},  # ✅ Ensuring string type
            "Customer_ID": {"S": str(record["Customer ID"]) if "Customer ID" in record else "N/A"},
            "Price": {"N": str(record["Price"]) if "Price" in record else "0.0"},  # ✅ Stored as a number
            "Payment_Method": {"S": str(record["Payment Method"]) if "Payment Method" in record else "N/A"},
            "Quantity": {"N": str(record["Quantity"]) if "Quantity" in record else "0"},  # ✅ Stored as a number
            "Total_Sales": {"N": str(record["Total Sales"]) if "Total Sales" in record else "0.0"},
            "Date": {"S": str(record["Date"]) if "Date" in record else "N/A"},
            "status": {"S": status}  # ✅ Default to "pending"
        }

    def process_and_store_data(self, structured_data, event_time, dep_data_type: str, business_id: str, business_region: str,
                               subscription_type: str, status: str):
        """
        Processes structured data in batches & stores it in DynamoDB using batch writes.

        Args:
            structured_data (Generator): Yields lists of parsed sales data.
            dep_data_type (str): The department type (e.g., 'sales', 'inventory').
        """
        table_name = f"{dep_data_type}_table"
        self.repository.ensure_table_exists(table_name)

        total_records = 0
        failed_records = 0

        for batch in structured_data:  # ✅ Iterate over batches (each batch contains multiple records)
            batch_items = []  # ✅ Store batch items for DynamoDB

            for record in batch:
                dynamo_item = self._convert_to_dynamodb_item(record, business_id, business_region, subscription_type,
                                                             status)
                batch_items.append({"PutRequest": {"Item": dynamo_item}})

                if len(batch_items) >= 25:  # ✅ DynamoDB batch write limit
                    failed_records += self.repository.batch_write_items(table_name, batch_items)
                    total_records += len(batch_items)
                    batch_items = []  # ✅ Reset batch list after writing

            # ✅ Write remaining records
            if batch_items:
                failed_records += self.repository.batch_write_items(table_name, batch_items)
                total_records += len(batch_items)

        # ✅ Determine the final status
        final_status = "Processed" if failed_records == 0 else "Partially Processed"
        # ✅ Ensure event_time is a string before passing it
        if isinstance(event_time, datetime):
            event_time = event_time.isoformat()
        self.update_routing_metadata_status(business_id, event_time, status=final_status)
        logger.info(
            f"✅ Successfully stored {total_records - failed_records} records in {table_name}, {failed_records} failed.")

    def _retry_operation(self, operation, operation_name, max_attempts=2, delay=2):
        """
        Retries an operation in case of transient failures.

        Args:
            operation (function): The function to retry.
            operation_name (str): Name of the operation for logging.
            max_attempts (int): Max number of retry attempts.
            delay (int): Initial delay in seconds.

        Returns:
            Any: The result of the operation if successful.
        """
        attempt = 0
        while attempt < max_attempts:
            try:
                return operation()
            except (BotoCoreError, ClientError) as e:
                logger.warning(f"⚠️ Retry {attempt + 1}/{max_attempts} for {operation_name}: {str(e)}")
                time.sleep(delay * (2 ** attempt))  # Exponential backoff
                attempt += 1
        raise Exception(f"❌ Max retries exceeded for {operation_name}")

    def update_routing_metadata_status(self, business_id: str, event_time: str, status: str):
        """
        Updates the status of the processed file in routing-metadata.

        Args:
            business_id (str): Unique business identifier.
            event_time (str | datetime): The exact event timestamp.
            status (str): New status to update (e.g., "Processed", "Partially Processed").
        """
        try:
            # ✅ Ensure `event_time` is a string (convert if needed)
            if isinstance(event_time, datetime):
                event_time = event_time.isoformat()  # Convert datetime to string

            # Safely get the table name from config, with fallback to "routing-metadata"
            try:
                routing_table_name = self.config["dynamodb"]["routing_metadata"]["table_name"]
            except (KeyError, TypeError):
                routing_table_name = "routing-metadata"

            self.repository.update_metadata_status(
                business_id=business_id,
                event_time=event_time,  # ✅ Always pass as string
                new_status=status,
                table_name=routing_table_name
            )
            logger.info(f"✅ Updated routing-metadata status to '{status}' for {business_id} at {event_time}")
        except Exception as e:
            logger.error(f"❌ Failed to update routing-metadata status for {business_id}: {str(e)}", exc_info=True)