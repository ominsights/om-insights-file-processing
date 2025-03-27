import json
import os
import boto3
import requests

from file_processor.repository.aoss.aoss_repository import AOSSRepository
from utils.logging.logger import Logger
from requests_aws4auth import AWS4Auth
from file_processor.search.index_manager import IndexTemplateManager

logger = Logger()

REGION = os.environ.get("AWS_REGION", "us-east-1")
SERVICE = "aoss"

# AWS SigV4 Auth setup
credentials = boto3.Session().get_credentials().get_frozen_credentials()
awsauth = AWS4Auth(
    credentials.access_key,
    credentials.secret_key,
    REGION,
    SERVICE,
    session_token=credentials.token
)

HEADERS = {"Content-Type": "application/json"}


class AOSSAdapter(AOSSRepository):
    def __init__(self, aoss_client, config):
        super().__init__(aoss_client, config)
        self.endpoint = config.get("aoss", {}).get("endpoint")
        self.index_name = config.get("aoss", {}).get("index_name")

    def index_unstructured_data(self):
        logger.info("Indexing unstructured data")

        # Optional: load and log the template (not used in AOSS, but can validate locally)
        try:
            index_template = IndexTemplateManager.get_template(self.index_name)
            logger.info("✅ Loaded index template successfully.")
        except Exception as e:
            logger.error(f"⚠️ Could not load template: {e}")

        # Index a sample document — this will auto-create the index in AOSS
        sample_doc = {
            "record_id": "doc-123",
            "business_id": "biz-001",
            "region": "amaravathi",
            "data_type": "sales",
            "department": "retail",
            "timestamp": "2025-03-26T20:00:00Z",
            "title": "High Sales Day",
            "description": "Achieved record sales for product X.",
            "amount": 12000.50,
            "status": "success",
            "tags": ["record", "sales"],
            "embedding": {
                "values": [0.01] * 1536  # Dummy embedding for test
            }
        }

        self.index_document(sample_doc)

    def index_document(self, document: dict):
        url = f"{self.endpoint}/{self.index_name}/_doc"
        response = requests.post(url, headers=HEADERS, auth=awsauth, data=json.dumps(document))

        if response.ok:
            logger.info("✅ Document indexed successfully — index should now exist.")
        else:
            logger.error(f"❌ Failed to index document: {response.status_code}")
            logger.error(response.text)

    def describe_collections(self):
        logger.info("Describing collections")
        return self.aoss_client.list_collections()

    def search(self, collection_id, query):
        logger.info(f"Searching collection {collection_id} with query: {query}")
        # TODO: Implement AOSS search endpoint logic
        pass