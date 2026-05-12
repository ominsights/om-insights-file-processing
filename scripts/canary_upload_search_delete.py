#!/usr/bin/env python3
"""Upload -> process -> chunk-check -> delete canary for File Processing.

This is intentionally environment-neutral. Point it at local BS/FP/Mongo during
development, or at prod endpoints after AWS/Atlas are ready. It verifies the
contract that matters most: a Ready document has chunks, and delete removes them.

Required env:
  OMINSIGHTS_CANARY_AUTH_TOKEN  Bearer token for Business Service user routes.
  MONGODB_URI                   MongoDB connection string.

Optional env:
  OMINSIGHTS_CANARY_API_BASE_URL  Default: http://localhost:8005/v1
  MONGODB_DATABASE                Default: business-service
  OMINSIGHTS_CANARY_TIMEOUT_SECONDS Default: 180
"""

from __future__ import annotations

import os
import sys
import time
import uuid
from dataclasses import dataclass

import httpx
from pymongo import MongoClient


@dataclass(frozen=True)
class CanaryConfig:
	api_base_url: str
	auth_token: str
	mongodb_uri: str
	mongodb_database: str
	timeout_seconds: int


def _load_config() -> CanaryConfig:
	api_base_url=os.getenv("OMINSIGHTS_CANARY_API_BASE_URL", "http://localhost:8005/v1").rstrip("/")
	auth_token=os.getenv("OMINSIGHTS_CANARY_AUTH_TOKEN", "").strip()
	mongodb_uri=os.getenv("MONGODB_URI", "").strip()
	mongodb_database=os.getenv("MONGODB_DATABASE", "business-service").strip()
	timeout_seconds=int(os.getenv("OMINSIGHTS_CANARY_TIMEOUT_SECONDS", "180"))
	missing=[]
	if not auth_token:
		missing.append("OMINSIGHTS_CANARY_AUTH_TOKEN")
	if not mongodb_uri:
		missing.append("MONGODB_URI")
	if missing:
		raise SystemExit(f"Missing required env var(s): {', '.join(missing)}")
	return CanaryConfig(api_base_url, auth_token, mongodb_uri, mongodb_database, timeout_seconds)


def _chunk_count(client: MongoClient, database: str, document_id: str) -> int:
	collection=client[database]["document_chunks"]
	return collection.count_documents({
		"$or": [
			{"document_id": document_id},
			{"metadata.document_id": document_id},
		]
	})


def _request_headers(config: CanaryConfig) -> dict[str, str]:
	return {"Authorization": f"Bearer {config.auth_token}"}


def main() -> int:
	config=_load_config()
	unique=f"fp-canary-{uuid.uuid4().hex[:8]}"
	filename=f"{unique}.txt"
	content=(
		f"{unique}\n\n"
		"This is a File Processing canary fixture. It should become searchable, "
		"then disappear after delete.\n"
	).encode("utf-8")
	document_id=None
	mongo_client=MongoClient(config.mongodb_uri)

	with httpx.Client(base_url=config.api_base_url, headers=_request_headers(config), timeout=30.0) as client:
		print(f"Uploading canary document to {config.api_base_url} ...")
		response=client.post(
			"/businesses/me/documents",
			files={"file": (filename, content, "text/plain")},
		)
		response.raise_for_status()
		payload=response.json()
		document_id=payload["data"]["document_id"]
		print(f"Uploaded document_id={document_id}; waiting for completed status ...")

		deadline=time.time() + config.timeout_seconds
		last_status="unknown"
		while time.time() < deadline:
			status_response=client.get(f"/businesses/me/documents/{document_id}")
			status_response.raise_for_status()
			status_payload=status_response.json()["data"]
			last_status=status_payload.get("status", "unknown")
			if last_status == "completed":
				break
			if last_status == "failed":
				raise RuntimeError(f"Document failed processing: {status_payload.get('processing_error')}")
			time.sleep(2)
		else:
			raise TimeoutError(f"Timed out waiting for completed status; last_status={last_status}")

		chunks=_chunk_count(mongo_client, config.mongodb_database, document_id)
		if chunks <= 0:
			raise RuntimeError(f"Document completed but no chunks were found for document_id={document_id}")
		print(f"Document completed with {chunks} chunk(s). Deleting ...")

		delete_response=client.delete(f"/businesses/me/documents/{document_id}")
		delete_response.raise_for_status()

		deadline=time.time() + 30
		while time.time() < deadline:
			chunks_after_delete=_chunk_count(mongo_client, config.mongodb_database, document_id)
			if chunks_after_delete == 0:
				print("Canary passed: upload -> completed -> chunks exist -> delete -> chunks gone.")
				return 0
			time.sleep(1)
		raise RuntimeError(f"Delete returned success but {chunks_after_delete} chunk(s) remain")


if __name__ == "__main__":
	try:
		raise SystemExit(main())
	except Exception as exc:
		print(f"Canary failed: {exc}", file=sys.stderr)
		raise SystemExit(1)
