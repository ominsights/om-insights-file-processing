from typing import Any

from shared_layer.logging import StructuredLogger

logger=StructuredLogger.get_logger("s3-adapter")


class S3Adapter:
	def __init__(self, config: dict, s3_client: Any = None):
		self.config=config
		if s3_client is None:
			import boto3
			s3_client=boto3.client("s3")
		self.s3_client=s3_client
	
	def get_object(self, bucket: str, key: str):
		try:
			response=self.s3_client.get_object(Bucket=bucket, Key=key)
			logger.info(f"Retrieved object from S3: {bucket}/{key}")
			return response['Body'].read()
		except Exception as e:
			logger.error(f"Error retrieving object from S3: {str(e)}")
			raise
	
	def put_object(self, bucket: str, key: str, body: bytes):
		try:
			response=self.s3_client.put_object(Bucket=bucket, Key=key, Body=body)
			logger.info(f"Uploaded object to S3: {bucket}/{key}")
			return response
		except Exception as e:
			logger.error(f"Error uploading object to S3: {str(e)}")
			raise
	
	def delete_object(self, bucket: str, key: str):
		try:
			response=self.s3_client.delete_object(Bucket=bucket, Key=key)
			logger.info(f"Deleted object from S3: {bucket}/{key}")
			return response
		except Exception as e:
			logger.error(f"Error deleting object from S3: {str(e)}")
			raise
	
	def list_objects(self, bucket: str, prefix: str = ''):
		try:
			response=self.s3_client.list_objects_v2(Bucket=bucket, Prefix=prefix)
			logger.info(f"Listed objects in S3: {bucket}/{prefix}")
			return response.get('Contents', [])
		except Exception as e:
			logger.error(f"Error listing objects in S3: {str(e)}")
			raise

	def list_object_versions(self, bucket: str, prefix: str = ''):
		"""List object versions and delete markers under a prefix for permanent rollback/delete."""
		try:
			objects=[]
			paginator=self.s3_client.get_paginator("list_object_versions")
			for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
				for field in ("Versions", "DeleteMarkers"):
					for item in page.get(field, []):
						key=item.get("Key")
						if not key:
							continue
						entry={"Key": key}
						version_id=item.get("VersionId")
						if version_id:
							entry["VersionId"]=version_id
						objects.append(entry)
			logger.info(f"Listed object versions in S3: {bucket}/{prefix}", count=len(objects))
			return objects
		except Exception as e:
			logger.error(f"Error listing object versions in S3: {str(e)}")
			raise

	def delete_objects(self, bucket: str, objects: list[dict[str, str]]):
		"""Delete S3 objects or object versions in API-sized batches."""
		try:
			for start in range(0, len(objects), 1000):
				batch=objects[start:start + 1000]
				if batch:
					self.s3_client.delete_objects(
						Bucket=bucket,
						Delete={"Objects": batch, "Quiet": True},
					)
			logger.info(f"Deleted object batch from S3: {bucket}", count=len(objects))
		except Exception as e:
			logger.error(f"Error deleting object batch from S3: {str(e)}")
			raise
