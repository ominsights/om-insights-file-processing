# file_processor/di/router_container.py
"""
Router Lambda DI Container.

Lightweight container for gate validation only.
Does NOT include heavy processing components (parser, chunker, embedder).

Responsibilities:
  - Gate Service (validates requests — duplicates, limits, rate)
  - SQS Client (sends validated messages to Worker queue)
  - MongoDB Client (for duplicate/limit checks)
  - S3 Adapter (for file existence checks)
  - Vertical Config Loader (for vertical-specific limits)

ALL values come from document_router_config.yaml — nothing hardcoded (Lesson 7).
Vertical-specific limits come from verticals_config.yaml.
Follows Context Engine DI patterns (Lesson 3).
"""
import os
import json

import boto3
from dependency_injector import containers, providers

from file_processor.config.vertical_loader import VerticalConfigLoader
from file_processor.exceptions import ConfigurationError
from file_processor.ingestion.gate import DocumentGate
from file_processor.services.router_service import RouterService
from shared_layer.aws.adapters.s3_adapter import S3Adapter
from shared_layer.core_container import CoreContainer
from shared_layer.logging import StructuredLogger

logger=StructuredLogger.get_logger("router-container")

# ── Config path ────────────────────────────────────────────────────────────
_CONFIG_PATH=os.path.join(os.path.dirname(__file__), "..", "config", "processing_lambdas_config",
						  "document_router_config.yaml", )
_STRICT_ENVIRONMENTS={"stage", "staging", "prod", "production"}


def _is_strict_environment() -> bool:
	return os.environ.get("ENVIRONMENT", "dev").strip().lower() in _STRICT_ENVIRONMENTS


def _has_mongodb_connection_config() -> bool:
	return bool(os.environ.get("MONGODB_URI") or os.environ.get("MONGODB_SECRET_NAME"))


def _build_router_overrides():
	overrides={}
	if os.getenv("WORKER_QUEUE_URL"):
		overrides.setdefault("sqs", {})["worker_queue_url"]=os.getenv("WORKER_QUEUE_URL")
	if os.getenv("S3_DOCUMENTS_BUCKET"):
		overrides.setdefault("s3", {})["documents_bucket"]=os.getenv("S3_DOCUMENTS_BUCKET")
	if os.getenv("MONGODB_DATABASE"):
		overrides.setdefault("mongodb", {})["database"]=os.getenv("MONGODB_DATABASE")
	return overrides


def _create_mongo_client(config):
	"""Create MongoDB client from config.

	Priority:
	  1. MONGODB_URI environment variable
	  2. config mongodb.default_uri
	"""
	import pymongo
	
	uri=os.environ.get("MONGODB_URI") or _load_secret_value("MONGODB_SECRET_NAME") or config.get("mongodb", {}).get(
		"default_uri", "mongodb://localhost:27017"
	)
	logger.info("Connecting to MongoDB", component="RouterContainer",
				uri_source="env" if os.environ.get("MONGODB_URI") else "config", )
	return pymongo.MongoClient(uri)


def _load_secret_value(env_var_name: str):
	secret_name=os.environ.get(env_var_name)
	if not secret_name:
		return None
	client=boto3.client("secretsmanager", region_name=os.environ.get("AWS_REGION", "ap-south-1"))
	payload=client.get_secret_value(SecretId=secret_name).get("SecretString", "")
	if not payload:
		return None
	try:
		data=json.loads(payload)
		if isinstance(data, dict):
			return data.get("value") or data.get("secret") or payload
	except json.JSONDecodeError:
		pass
	return payload


def _create_sqs_client():
	"""Create SQS client for sending messages to Worker queue."""
	import boto3
	
	return boto3.client("sqs", region_name=os.environ.get("AWS_REGION", "ap-south-1"))


class RouterContainer(CoreContainer):
	"""
	Router Lambda DI Container.

	Lightweight container for gate validation:
	- MongoDB client (duplicate/limit checks)
	- S3 adapter (file existence)
	- Gate service (validation logic)
	- SQS client (forward to Worker queue)

	Does NOT include:
	- Parser (heavy, not needed for validation)
	- Chunker (heavy, not needed for validation)
	- Embedder (heavy, not needed for validation)
	- Vector stores (not needed for validation)
	"""
	
	wiring_config=containers.WiringConfiguration(modules=["file_processor.src.router_handler"])
	
	# ── Config ──────────────────────────────────────────────────────────────
	
	router_config=providers.Configuration()
	router_config.from_yaml(_CONFIG_PATH)
	router_config.from_dict(_build_router_overrides())
	
	# ── S3 Adapter (for file existence checks) ──────────────────────────────
	
	s3_adapter=providers.Singleton(S3Adapter, config=router_config)
	
	# ── MongoDB Client ──────────────────────────────────────────────────────
	
	mongo_client=providers.Singleton(_create_mongo_client, config=router_config)
	
	# ── SQS Client (for forwarding to Worker queue) ─────────────────────────
	
	sqs_client=providers.Singleton(_create_sqs_client)
	
	# ── Vertical Config Loader ──────────────────────────────────────────────
	
	vertical_config_loader=providers.Singleton(VerticalConfigLoader)
	
	# ── Gate Service ────────────────────────────────────────────────────────
	
	gate_service=providers.Factory(DocumentGate, mongo_client=mongo_client, s3_adapter=s3_adapter, config=router_config,
								   vertical_loader=vertical_config_loader, )
	
	# ── Router Service (business logic — injected into handler) ──────────
	
	router_service=providers.Factory(RouterService, gate_service=gate_service, sqs_client=sqs_client,
									 worker_queue_url=router_config.sqs.worker_queue_url, )


def validate_router_configuration(container: RouterContainer) -> None:
	"""Validate Router container configuration."""
	try:
		# Check required config values
		if _is_strict_environment() and not _has_mongodb_connection_config():
			raise ConfigurationError(message="MongoDB URI or secret name is required",
									 details={"config_key": "mongodb.default_uri"}, )

		if _is_strict_environment() and not os.environ.get("S3_DOCUMENTS_BUCKET"):
			raise ConfigurationError(message="S3 documents bucket must be explicitly configured in strict environments",
									 details={"config_key": "s3.documents_bucket"}, )

		worker_queue_url=container.router_config.sqs.worker_queue_url()
		if not worker_queue_url:
			raise ConfigurationError(message="Worker queue URL is required",
									 details={"config_key": "sqs.worker_queue_url"}, )
		
		logger.info("Router configuration validated successfully")
	except ConfigurationError:
		raise
	except Exception as e:
		raise ConfigurationError(message=f"Router configuration validation failed: {e}", details={"error": str(e)},
								 cause=e, )
