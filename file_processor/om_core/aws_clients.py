import boto3

class AWSClientProvider:
    """Manages AWS Client connections to improve reusability and testing."""

    def __init__(self, config):
        self.config = config
        self._s3_client = None
        self._dynamodb_client = None

    @property
    def s3_client(self):
        if self._s3_client is None:
            self._s3_client = boto3.client("s3", region_name=self.config.get("aws_region", "us-east-1"))
        return self._s3_client

    @property
    def dynamodb_client(self):
        if self._dynamodb_client is None:
            self._dynamodb_client = boto3.client("dynamodb", region_name=self.config.get("aws_region", "us-east-1"))
        return self._dynamodb_client

    def close(self):
        """Closes AWS Clients (if needed)."""
        if self._s3_client:
            self._s3_client = None
        if self._dynamodb_client:
            self._dynamodb_client = None