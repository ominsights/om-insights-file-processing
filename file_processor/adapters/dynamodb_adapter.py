import boto3
from file_processor.om_core.utils.logging.logger import Logger

class DynamoRepository:
    def __init__(self, config: dict, logger: Logger):
        self.config = config
        self.logger = logger
        self.dynamodb = boto3.resource('dynamodb')
        self.table = self.dynamodb.Table(self.config['table_name'])

    def put_item(self, item: dict):
        try:
            response = self.table.put_item(Item=item)
            self.logger.info(f"Item added to DynamoDB: {item['id']}")
            return response
        except Exception as e:
            self.logger.error(f"Error adding item to DynamoDB: {str(e)}")
            raise

    def get_item(self, key: dict):
        try:
            response = self.table.get_item(Key=key)
            return response.get('Item')
        except Exception as e:
            self.logger.error(f"Error getting item from DynamoDB: {str(e)}")
            raise

    def update_item(self, key: dict, update_expression: str, expression_attribute_values: dict):
        try:
            response = self.table.update_item(
                Key=key,
                UpdateExpression=update_expression,
                ExpressionAttributeValues=expression_attribute_values
            )
            self.logger.info(f"Item updated in DynamoDB: {key}")
            return response
        except Exception as e:
            self.logger.error(f"Error updating item in DynamoDB: {str(e)}")
            raise

    def delete_item(self, key: dict):
        try:
            response = self.table.delete_item(Key=key)
            self.logger.info(f"Item deleted from DynamoDB: {key}")
            return response
        except Exception as e:
            self.logger.error(f"Error deleting item from DynamoDB: {str(e)}")
            raise