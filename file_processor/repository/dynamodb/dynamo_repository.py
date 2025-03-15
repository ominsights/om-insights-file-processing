from botocore.exceptions import ClientError, BotoCoreError


class DynamoRepository:
    """Repository class for data operations with DynamoDB."""

    def __init__(self, dynamodb_client, config, logger):
        """Initialize the repository with a DynamoDB client."""
        self.dynamodb = dynamodb_client
        self.config = config
        self.logger = logger

    def ensure_table_exists(self, table_name: str):
        """Creates the table if it does not exist and waits until it's active."""
        try:
            # Check if the table exists
            self.dynamodb.describe_table(TableName=table_name)
            self.logger.info(f"✅ Table {table_name} already exists.")
            return
        except self.dynamodb.exceptions.ResourceNotFoundException:
            self.logger.info(f"🛠️ Table {table_name} does not exist. Creating...")

        # Create the table
        try:
            self.dynamodb.create_table(
                TableName=table_name,
                KeySchema=[
                    {"AttributeName": "business_id", "KeyType": "HASH"},
                    {"AttributeName": "upload_timestamp", "KeyType": "RANGE"}
                ],
                AttributeDefinitions=[
                    {"AttributeName": "business_id", "AttributeType": "S"},
                    {"AttributeName": "upload_timestamp", "AttributeType": "S"}
                ],
                BillingMode="PAY_PER_REQUEST",
            )
            self.logger.info(f"⏳ Waiting for {table_name} to become active...")
            self.dynamodb.get_waiter("table_exists").wait(TableName=table_name)
            self.logger.info(f"✅ Table {table_name} is now active.")
        except ClientError as e:
            self.logger.error(f"❌ Failed to create table {table_name}: {e}")
            raise

    def put_item(self, table_name: str, item: dict):
        """Inserts a single item into DynamoDB."""
        try:
            self.dynamodb.put_item(TableName=table_name, Item=item)
        except ClientError as e:
            self.logger.error(f"❌ Error inserting item into {table_name}: {e}")

    def batch_write_items(self, table_name: str, batch_items: list):
        """
        Writes multiple items to DynamoDB in batches of 25 (DynamoDB's limit).

        Args:
            table_name (str): The target DynamoDB table.
            batch_items (list): List of items to be written in batch.

        Returns:
            int: Number of unprocessed records.
        """
        if not batch_items:
            return 0  # Nothing to process

        failed_records = 0
        try:
            response = self.dynamodb.batch_write_item(RequestItems={table_name: batch_items})
            unprocessed_items = response.get("UnprocessedItems", {}).get(table_name, [])

            if unprocessed_items:
                self.logger.warning(f"⚠️ {len(unprocessed_items)} records not processed, retrying...")
                failed_records += len(unprocessed_items)

            return failed_records

        except (ClientError, BotoCoreError) as e:
            self.logger.error(f"❌ Batch write error: {str(e)}")
            return len(batch_items)  # Assume all failed if there's an error