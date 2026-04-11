"""
File Processing Service — Local FastAPI entry point.

Prod:  SQS → Worker Lambda handler
Local: BS → POST /process → same WorkerService.process_record()

This is a thin HTTP wrapper around the same worker pipeline that Lambda runs.
Only used for local development — prod uses Lambda handlers directly.
"""
import json
import os

from dotenv import load_dotenv
load_dotenv()
os.environ.setdefault("ENVIRONMENT", "local")

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import Optional

from file_processor.di.worker_container import WorkerContainer, validate_worker_configuration
from shared_layer.logging import StructuredLogger, DevLoggingMiddleware

logger = StructuredLogger.get_logger("file-processing-api")

# ── Cold start (same as Lambda module-level init) ───────────────────────────
container = WorkerContainer()
validate_worker_configuration(container)
worker_service = container.worker_service()

app = FastAPI(title="File Processing Service", version="1.0.0")

# Dev request/response logging (local only — logs full bodies)
if os.getenv("ENVIRONMENT", "local") != "production":
    app.add_middleware(DevLoggingMiddleware, service_name="file-processing")


class ProcessRequest(BaseModel):
    """Same fields as the SQS message body."""
    document_id: str
    user_id: str
    business_id: str
    filename: str
    mime_type: str
    s3_bucket: str = "local"
    s3_key: str
    file_size: int
    vertical: str = "legal"
    action: str = "parse"


@app.post("/process")
def process_document(req: ProcessRequest):
    """Process a document — local equivalent of Worker Lambda."""
    # Build the same SQS record structure that WorkerService expects
    sqs_record = {
        "messageId": f"local-{req.document_id}",
        "body": req.model_dump_json(),
    }

    try:
        result = worker_service.process_record(sqs_record)
        return result
    except Exception as e:
        logger.error("Processing failed", document_id=req.document_id, error=str(e))
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/health")
def health():
    return {"status": "ok", "service": "file-processing"}
