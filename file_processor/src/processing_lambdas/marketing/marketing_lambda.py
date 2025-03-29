import urllib3
from utils.logging.logger import Logger
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
import random
import json
import boto3
import os
import logging
import requests
from requests_aws4auth import AWS4Auth


logger = Logger()


# ---------------------------------------------
# AOSS CONFIGURATION
# ---------------------------------------------
REGION = os.environ.get("AWS_REGION", "us-east-1")
SERVICE = "es"  # For Amazon OpenSearch-managed domains, keep this as "es".
INDEX_NAME = "sales_template_v1"
AOSS_ENDPOINT = "https://localhost:9201"

HEADERS = {"Content-Type": "application/json"}

credentials = boto3.Session().get_credentials().get_frozen_credentials()
awsauth = AWS4Auth(
    credentials.access_key,
    credentials.secret_key,
    REGION,
    SERVICE,
    session_token=credentials.token
)

# ---------------------------------------------
# Index Template
# ---------------------------------------------
INDEX_TEMPLATE = {
    "settings": {
        "index": {
            "knn": True,
            "number_of_shards": 1,
            "number_of_replicas": 1,
            "knn.algo_param.ef_search": 100,
            "knn.algo_param.ef_construction": 128,
            "knn.algo_param.m": 24
        }
    },
    "mappings": {
        "properties": {
            "record_id": {"type": "keyword"},
            "business_id": {"type": "keyword"},
            "region": {"type": "keyword"},
            "data_type": {"type": "keyword"},
            "department": {"type": "keyword"},
            "timestamp": {"type": "date"},
            "title": {"type": "text", "analyzer": "standard"},
            "description": {"type": "text", "analyzer": "standard"},
            "amount": {"type": "float"},
            "status": {"type": "keyword"},
            "tags": {"type": "keyword"},
            "embedding": {
                "type": "knn_vector",
                "dimension": 1536,
                "method": {
                    "name": "hnsw",
                    "space_type": "innerproduct",
                    "engine": "faiss"
                }
            }
        }
    }
}


def lambda_handler(event, context):
    """
    Main Lambda entrypoint:
    1. Create the AOSS index if it doesn't exist.
    2. Insert a sample document with a 1536-dim embedding.
    """
    try:
        logger.info("🚀 Starting AOSS index creation + document insertion")

        create_index()         # 1. Create index (idempotent).
        index_sample_document() # 2. Index a dummy document.

        return {
            "statusCode": 200,
            "body": json.dumps("✅ AOSS index created and document indexed.")
        }

    except Exception as e:
        logger.error(f"❌ Unexpected Error: {e}", exc_info=True)
        return {
            "statusCode": 500,
            "body": json.dumps(f"❌ Error: {str(e)}")
        }


def create_index():
    """
    Creates the index using the template (mapping + settings).
    If the index already exists, logs a message and does nothing.
    """
    url = f"{AOSS_ENDPOINT}/{INDEX_NAME}"
    logger.info(f"🔧 Creating index: {INDEX_NAME}")

    # Send PUT request with the specified template.
    response = requests.put(url, headers=HEADERS, auth=awsauth, data=json.dumps(INDEX_TEMPLATE),verify=False)

    # Check the response for success or 'already exists'.
    if response.ok:
        logger.info("✅ Index created successfully.")
    elif response.status_code == 400 and "resource_already_exists_exception" in response.text:
        logger.info("ℹ️ Index already exists. Skipping creation.")
    else:
        logger.error(f"❌ Index creation failed: {response.status_code}")
        logger.error(response.text)
        raise Exception("Index creation failed.")


def index_sample_document():
    """
    Indexes a single sample document with a 1536-dimensional vector.
    Validates that the 'embedding' array has length 1536 before sending.
    """
    embedding_vector = [random.random() for _ in range(1536)]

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
        "embedding": embedding_vector  # ✅ Flat list, not wrapped in "values"
    }

    # Double-check we have the correct dimension
    emb_dim = len(sample_doc["embedding"])  # ✅ Correct: embedding is now a list    logger.info(f"📏 Embedding dimension: {emb_dim}")
    if emb_dim != 1536:
        raise ValueError(f"Embedding has dimension {emb_dim}, expected 1536.")

    url = f"{AOSS_ENDPOINT}/{INDEX_NAME}/_doc"
    response = requests.post(url, headers=HEADERS, auth=awsauth, data=json.dumps(sample_doc),verify=False)

    if response.ok:
        logger.info("✅ Document indexed successfully.")
    else:
        logger.error(f"❌ Document index failed: {response.status_code}")
        logger.error(response.text)
        raise Exception("Document indexing failed.")

if __name__ == "__main__":
    logger.info("Running OpenSearch index setup locally as Lambda would...")
    lambda_handler({}, {})