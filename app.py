"""
File Processing Service — Local FastAPI entry point.

Prod:  SQS → Worker Lambda handler
Local: BS → POST /process → same WorkerService.process_record()

This is a thin HTTP wrapper around the same worker pipeline that Lambda runs.
Only used for local development — prod uses Lambda handlers directly.
"""
import os
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

load_dotenv()
os.environ.setdefault("ENVIRONMENT", "local")

from file_processor.ingestion.gate import DocumentGate  # noqa: E402
from file_processor.lambdas.worker.container import WorkerContainer, validate_worker_configuration  # noqa: E402
from file_processor.models.document import DocumentProcessingMessage  # noqa: E402
from shared_layer.logging import DevLoggingMiddleware, StructuredLogger  # noqa: E402

logger = StructuredLogger.get_logger("file-processing-api")

# ── Cold start (same as Lambda module-level init) ───────────────────────────
container = WorkerContainer()
validate_worker_configuration(container)
worker_service = container.worker_service()
gate_service = DocumentGate(
    mongo_client=container.mongo_client(),
    object_storage=container.object_storage(),
    config=container.worker_config,
    vertical_loader=container.vertical_config_loader(),
)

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
    vertical: str = "all"
    metadata: dict[str, Any] | None = None
    processing_mode: str = "default"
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


@app.post("/gate-check")
def gate_check(req: ProcessRequest):
    """Dry-run the production gate locally without forwarding to Worker SQS."""
    try:
        message = DocumentProcessingMessage(**req.model_dump())
        # Alignment note: mark_processing=False keeps this endpoint a confidence
        # harness, while RouterService still uses the mutating production path.
        return gate_service.validate_and_route(message, mark_processing=False).model_dump()
    except Exception as e:
        logger.error("Gate check failed", document_id=req.document_id, error=str(e))
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/health")
def health():
    return {"status": "ok", "service": "file-processing"}
