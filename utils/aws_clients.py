import boto3

class AWSClientProvider:
    """Manages AWS Client connections with optional credential overrides."""

    def __init__(self, config):
        self.config = config
        self._s3_client = None
        self._dynamodb_client = None
        self._aoss_client = None
        self._bedrock_client = None

        self._aws_region = self.config.get("aws_region", "us-east-1")

        # Optional credentials from config
        self._credentials = {
            "aws_access_key_id": self.config.get("aws_access_key_id"),
            "aws_secret_access_key": self.config.get("aws_secret_access_key"),
            "aws_session_token": self.config.get("aws_session_token")  # Optional
        }

        # Remove None values to fallback on default provider chain
        self._credentials = {k: v for k, v in self._credentials.items() if v}

    def _build_client(self, service_name):
        return boto3.client(
            service_name,
            region_name=self._aws_region,
            **self._credentials
        )

    @property
    def s3_client(self):
        if self._s3_client is None:
            self._s3_client = self._build_client("s3")
        return self._s3_client

    @property
    def dynamodb_client(self):
        if self._dynamodb_client is None:
            self._dynamodb_client = self._build_client("dynamodb")
        return self._dynamodb_client

    @property
    def aoss_client(self):
        if self._aoss_client is None:
            self._aoss_client = self._build_client("opensearchserverless")
        return self._aoss_client

    @property
    def bedrock_client(self):
        if self._bedrock_client is None:
            self._bedrock_client = self._build_client("bedrock-runtime")
        return self._bedrock_client

    def close(self):
        """Closes AWS Clients (if needed)."""
        if self._s3_client:
            self._s3_client = None
        if self._dynamodb_client:
            self._dynamodb_client = None
        if self._aoss_client:
            self._aoss_client = None
        if self._bedrock_client:
            self._bedrock_client = None