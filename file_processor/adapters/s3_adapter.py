import boto3
from file_processor.om_core.utils.logging.logger import Logger

class S3Adapter:
    def __init__(self, config: dict, logger: Logger):
        self.config = config
        self.logger = logger
        self.s3_client = boto3.client('s3')

    def get_object(self, bucket: str, key: str):
        try:
            response = self.s3_client.get_object(Bucket=bucket, Key=key)
            self.logger.info(f"Retrieved object from S3: {bucket}/{key}")
            return response['Body'].read()
        except Exception as e:
            self.logger.error(f"Error retrieving object from S3: {str(e)}")
            raise

    def put_object(self, bucket: str, key: str, body: bytes):
        try:
            response = self.s3_client.put_object(Bucket=bucket, Key=key, Body=body)
            self.logger.info(f"Uploaded object to S3: {bucket}/{key}")
            return response
        except Exception as e:
            self.logger.error(f"Error uploading object to S3: {str(e)}")
            raise

    def delete_object(self, bucket: str, key: str):
        try:
            response = self.s3_client.delete_object(Bucket=bucket, Key=key)
            self.logger.info(f"Deleted object from S3: {bucket}/{key}")
            return response
        except Exception as e:
            self.logger.error(f"Error deleting object from S3: {str(e)}")
            raise

    def list_objects(self, bucket: str, prefix: str = ''):
        try:
            response = self.s3_client.list_objects_v2(Bucket=bucket, Prefix=prefix)
            self.logger.info(f"Listed objects in S3: {bucket}/{prefix}")
            return response.get('Contents', [])
        except Exception as e:
            self.logger.error(f"Error listing objects in S3: {str(e)}")
            raise