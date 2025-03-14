import os
import time
from datetime import datetime

import boto3
from botocore.exceptions import ClientError
from file_processor.utils.logging.logger import Logger


class DynamoRepository:
    """Repository class for data operations with DynamoDB."""

    def __init__(self, dynamodb_client, config, logger):
        """Initialize the repository with a DynamoDB table."""
        self.dynamodb = dynamodb_client
        self.config = config
        self.logger = logger


    def _table_exists(self, table_name: str) -> bool:
        """Checks if a DynamoDB table exists."""
        try:
            self.dynamodb.describe_table(TableName=table_name)
            return True
        except self.dynamodb.exceptions.ResourceNotFoundException:
            return False
        except ClientError as e:
            self.logger.error(f"Error checking table {table_name}: {e}")
            return False

    def _create_table(self, table_name: str):
        """Creates a new DynamoDB table if it does not exist."""
        try:
            self.logger.info(f"🛠️ Creating DynamoDB table: {table_name}...")
            self.dynamodb.create_table(
                TableName=table_name,
                KeySchema=[
                    {"AttributeName": "PK", "KeyType": "HASH"},  # Partition Key
                    {"AttributeName": "SK", "KeyType": "RANGE"}  # Sort Key (Timestamp)
                ],
                AttributeDefinitions=[
                    {"AttributeName": "PK", "AttributeType": "S"},
                    {"AttributeName": "SK", "AttributeType": "S"}
                ],
                BillingMode="PAY_PER_REQUEST",
            )
            self.logger.info(f"✅ Table {table_name} created successfully.")
        except ClientError as e:
            self.logger.error(f"❌ Failed to create table {table_name}: {e}")

    def put_item(self, table_name: str, item: dict):
        """Inserts a single item into DynamoDB."""
        try:
            if not self._table_exists(table_name):
                self._create_table(table_name)

            self.dynamodb.put_item(TableName=table_name, Item=item)
            self.logger.info(f"✅ Successfully inserted item into {table_name}: {item}")
        except ClientError as e:
            self.logger.error(f"❌ Error inserting item into {table_name}: {e}")