# file_processor/repository/dynamodb_adapter.py

import time
from botocore.exceptions import ClientError, BotoCoreError
from typing import Dict, List, Optional
from boto3.dynamodb.conditions import Key

from file_processor.repository.dynamodb.dynamo_repository import DynamoRepository
from shared_layer.logging.logger import Logger

logger = Logger()

class DynamoDBAdapter(DynamoRepository):
    """
    Concrete adapter implementing DynamoDB repository methods.
    """

    def __init__(self, dynamodb_client, config):
        self.dynamodb = dynamodb_client
        self.config = config

    def ensure_table_exists(
            self,
            table_name: str,
            primary_key: str = "session_id",
            sort_key: str = "timestamp",
            gsi_definitions: list[dict] = None,
    ) -> None:
        """
        Ensures a DynamoDB table exists with optional sort key and global secondary indexes (GSIs).

        Args:
            table_name (str): Name of the table.
            primary_key (str): Partition key name.
            sort_key (str): Optional sort key name. If None, only partition key is used.
            gsi_definitions (list): Optional list of GSIs to create.
                Each GSI dict should contain:
                {
                    "IndexName": str,
                    "PartitionKey": str,
                    "SortKey": Optional[str],
                    "ProjectionType": str (e.g., "ALL", "KEYS_ONLY", "INCLUDE"),
                    "NonKeyAttributes": Optional[List[str]] (for INCLUDE projection)
                }
        """
        try:
            self.dynamodb.describe_table(TableName=table_name)
            logger.info(f"✅ Table {table_name} already exists.")
            return
        except self.dynamodb.exceptions.ResourceNotFoundException:
            logger.info(f"🛠️ Table {table_name} does not exist. Creating...")

        key_schema = [{"AttributeName": primary_key, "KeyType": "HASH"}]
        attribute_definitions = [{"AttributeName": primary_key, "AttributeType": "S"}]

        if sort_key:
            key_schema.append({"AttributeName": sort_key, "KeyType": "RANGE"})
            attribute_definitions.append({"AttributeName": sort_key, "AttributeType": "S"})

        global_secondary_indexes = []
        if gsi_definitions:
            for gsi in gsi_definitions:
                gsi_key_schema = [{"AttributeName": gsi["PartitionKey"], "KeyType": "HASH"}]
                attribute_definitions.append({"AttributeName": gsi["PartitionKey"], "AttributeType": "S"})
                if "SortKey" in gsi and gsi["SortKey"]:
                    gsi_key_schema.append({"AttributeName": gsi["SortKey"], "KeyType": "RANGE"})
                    attribute_definitions.append({"AttributeName": gsi["SortKey"], "AttributeType": "S"})

                projection = {
                    "ProjectionType": gsi.get("ProjectionType", "ALL")
                }
                if projection["ProjectionType"] == "INCLUDE":
                    projection["NonKeyAttributes"] = gsi.get("NonKeyAttributes", [])

                global_secondary_indexes.append({
                    "IndexName": gsi["IndexName"],
                    "KeySchema": gsi_key_schema,
                    "Projection": projection
                })

        try:
            self.dynamodb.create_table(
                TableName=table_name,
                KeySchema=key_schema,
                AttributeDefinitions=attribute_definitions,
                BillingMode="PAY_PER_REQUEST",
                GlobalSecondaryIndexes=global_secondary_indexes if global_secondary_indexes else None
            )
            logger.info(f"⏳ Waiting for {table_name} to become active...")
            self.dynamodb.get_waiter("table_exists").wait(TableName=table_name)
            logger.info(f"✅ Table {table_name} is now active.")
        except ClientError as e:
            logger.error(f"❌ Failed to create table {table_name}: {e}")
            raise
    def put_item(self, table_name: str, item: Dict) -> None:
        """
        Inserts a single item into DynamoDB, ensuring the table exists first.
        """
        try:
            self.ensure_table_exists(table_name)
            self.dynamodb.put_item(TableName=table_name, Item=item)
            logger.info(f"✅ Successfully inserted item into {table_name}")
        except ClientError as e:
            logger.error(f"❌ Error inserting item into {table_name}: {e}")
            raise

    def batch_write_items(self, table_name: str, batch_items: List[Dict]) -> int:
        """
        Writes multiple items to DynamoDB in batches of 25 (DynamoDB's limit).
        Returns number of unprocessed/failed items.
        """
        if not batch_items:
            return 0  # Nothing to process

        failed_records = 0
        try:
            response = self.dynamodb.batch_write_item(RequestItems={table_name: batch_items})
            unprocessed_items = response.get("UnprocessedItems", {}).get(table_name, [])
            if unprocessed_items:
                logger.warning(f"⚠️ {len(unprocessed_items)} records not processed in batch write.")
                failed_records += len(unprocessed_items)
            return failed_records
        except (ClientError, BotoCoreError) as e:
            logger.error(f"❌ Batch write error: {str(e)}")
            return len(batch_items)  # If there's a total failure, assume all failed

    def update_metadata_status(self, business_id: str, event_time: str, new_status: str, table_name: str):
        """
        Updates the status of a file metadata entry in the DynamoDB table.
        """
        upload_timestamp = event_time  # Convert if needed outside
        try:
            key = {
                "business_id": {"S": business_id},
                "upload_timestamp": {"S": upload_timestamp}
            }

            response = self.dynamodb.update_item(
                TableName=table_name,
                Key=key,
                UpdateExpression="SET #s = :new_status",
                ExpressionAttributeNames={"#s": "status"},
                ExpressionAttributeValues={":new_status": {"S": new_status}},
                ConditionExpression="attribute_exists(business_id) AND attribute_exists(upload_timestamp)",
                ReturnValues="UPDATED_NEW"
            )
            logger.info(f"✅ Updated status for {business_id} at {upload_timestamp} -> {new_status}")
            return response
        except ClientError as e:
            if e.response['Error']['Code'] == 'ConditionalCheckFailedException':
                logger.warning(f"⚠️ Record not found for update: {business_id} | {upload_timestamp}")
            else:
                logger.error(f"❌ Failed to update metadata status: {str(e)}", exc_info=True)
            return None
        except Exception as e:
            logger.error(f"❌ Unexpected error updating metadata status: {str(e)}", exc_info=True)
            return None

    def get_records_by_business_id(self, business_id: str, region: str, table_name: str) -> List[dict]:
        response = self.dynamodb.query(
            TableName=table_name,
            KeyConditionExpression="business_id = :id",
            ExpressionAttributeValues={":id": {"S": business_id}}
        )
        return response.get("Items", [])

    def get_item_by_session_id(self, session_id: str, table_name) -> Optional[Dict]:
        self.ensure_table_exists(table_name)
        response = self.dynamodb.query(
            TableName=table_name,
            KeyConditionExpression=Key("session_id").eq(session_id)
        )
        items = response.get("Items")
        return items[0] if items else None

    def upsert_item(self, session_id: str, item: Dict, table_name: str) -> None:
        """
        Upserts an item into DynamoDB. If the item exists, it will be updated; otherwise, it will be inserted.
        """
        try:
            self.ensure_table_exists(table_name)
            # Use put_item for upsert operation
            self.dynamodb.put_item(TableName=table_name, Item=item)
            logger.info(f"✅ Successfully upserted item with session_id {session_id} into {table_name}")
        except ClientError as e:
            logger.error(f"❌ Error upserting item with session_id {session_id} into {table_name}: {e}")
            raise
