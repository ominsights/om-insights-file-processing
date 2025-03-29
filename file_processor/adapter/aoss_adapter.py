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

    def index_unstructured_data(self, processed_data):
        logger.info("Indexing unstructured data")

        # Step 1: Load the index template
        try:
            index_template = IndexTemplateManager.get_template(self.index_name)
            logger.info("✅ Loaded index template successfully.")
        except Exception as e:
            logger.error(f"⚠️ Could not load template: {e}")
            raise e

        # Step 2: Ensure index exists (create if not)
        self.create_index_if_not_exists(index_template)

        # Step 3: Index the actual processed document
        self.index_document(processed_data)

    def create_index_if_not_exists(self, template: dict):
        """
        Creates the index if it doesn't exist. Logs and skips if it already exists.
        """
        url = f"{self.endpoint}/{self.index_name}"
        logger.info(f"🔍 Checking/creating index: {self.index_name}")

        response = requests.put(url, headers=HEADERS, auth=awsauth, data=json.dumps(template))

        if response.ok:
            logger.info("✅ Index created successfully.")
        elif response.status_code == 400 and "resource_already_exists_exception" in response.text:
            logger.info("ℹ️ Index already exists. Using existing one.")
        else:
            logger.error(f"❌ Index creation failed: {response.status_code}")
            logger.error(response.text)
            raise Exception("Index creation failed.")

    def index_document(self, document: dict):
        url = f"{self.endpoint}/{self.index_name}/_doc"
        response = requests.post(url, headers=HEADERS, auth=awsauth, data=json.dumps(document))

        if response.ok:
            logger.info("✅ Document indexed successfully.")
        else:
            logger.error(f"❌ Failed to index document: {response.status_code}")
            logger.error(response.text)
            raise Exception("Document indexing failed.")

    def describe_collections(self):
        logger.info("Describing collections")
        return self.aoss_client.list_collections()

    def search(self, collection_id, query):
        logger.info(f"Searching collection {collection_id} with query: {query}")
        # TODO: Implement AOSS search endpoint logic
        pass