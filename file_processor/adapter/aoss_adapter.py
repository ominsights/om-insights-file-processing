import json
import os

import boto3

from file_processor.repository.aoss.aoss_repository import AOSSRepository
from utils.logging.logger import Logger
import requests
from requests_aws4auth import AWS4Auth
logger = Logger()  # Logger instance for logging
REGION = os.environ.get("AWS_REGION", "us-east-1")
SERVICE = "aoss"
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
        # Additional initialization for AOSSAdapter specific logic

    def index_unstructured_data(self):
        # Implementation for indexing unstructured data
        logger.info("Indexing unstructured data")
        self.create_index_if_not_exists(endpoint=self.config["aoss_endpoint"], index_name=self.config["aoss_index_name"], template=self.config["aoss_index_template"])
        # Add your implementation here
        pass

    def describe_collections(self):
        logger.info("Describing collections")
        return self.aoss_client.list_collections()

    def search(self, collection_id, query):
        logger.info(f"Searching collection {collection_id} with query: {query}")
        # Implement the search logic here
        # For example:
        # return self.aoss_client.search(
        #     collectionName=collection_id,
        #     text=query
        # )
        pass

    @staticmethod
    def create_index_if_not_exists(endpoint: str, index_name: str, template: dict):
        """Create index if it doesn't already exist"""
        exists = requests.get(f"{endpoint}/indexes/{index_name}", auth=awsauth)
        if exists.status_code == 200:
            print(f"✅ Index already exists: {index_name}")
            return

        print(f"🚀 Creating index: {index_name}")
        resp = requests.put(
            f"{endpoint}/indexes/{index_name}",
            headers=HEADERS,
            auth=awsauth,
            data=json.dumps(template)
        )

        if resp.ok:
            print(f"✅ Index created: {index_name}")
        else:
            print(f"❌ Failed to create index {index_name}: {resp.status_code}")
            print(resp.text)