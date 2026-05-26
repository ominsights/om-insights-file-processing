# om-insights-file-processing

Document processing pipeline for OmInsights. Transforms uploaded documents into searchable, AI-ready content (parse -> chunk -> embed -> store).

For first-run setup, use the workspace-root `../.env.local` with `../start_all.sh`.
For standalone runs, use this repo's `.env.example` as a reference template and export
values in your shell.

## What This Service Does

- Downloads raw files from S3 (or local disk in dev)
- Parses documents to Markdown (local/dev can use LlamaParse; prod CDK currently pins BasicText for confidential data boundary safety)
- Chunks text into RAG-ready segments (header-based, paragraph, recursive)
- Generates vector embeddings (local/default OpenAI; prod-entry CDK pins Bedrock Titan)
- Writes chunks + embeddings to MongoDB `document_chunks`
- Writes reference files (extracted text + metadata) to S3
- Updates document status in MongoDB `documents`

## Architecture

```
UI -> Business Service (upload, auth, metadata) -> SQS -> FP (processing)
```

- **Production:** BS -> SQS Input Queue -> Router Lambda (gate) -> SQS Worker Queue -> Worker Lambda
- **Local dev:** BS -> POST http://localhost:8002/process -> Worker pipeline directly (no gate)

FP is a pure async worker. No auth, no user-facing surface. Triggered by Business Service only.

## Local Development

```bash
cd om-insights-file-processing

# Install dependencies
pip install -r requirements.txt

# Optional only while editing shared locally:
# pip install -e ../ominsights-shared

# Configure required values in the current shell, using .env.example as the
# reference template.
# Keep LOCAL_UPLOAD_DIR pointed at ../om-insights-business-service/uploads/documents
# so local FP reads the raw files written by Business Service.

# Run (port 8002)
uvicorn app:app --port 8002 --reload
```

Requires:
- MongoDB running locally (or `MONGODB_URI` set)
- `OPENAI_API_KEY` environment variable
- Business Service running on port 8005 (triggers FP after upload)
- Optional: `LLAMAPARSE_API_KEY` for high-quality local/dev PDF parsing. Production must set `PARSER_PROVIDER` deliberately; current CDK uses `basic_text`.

## Authoritative Documentation

**Current-state truth:** `../ominsights-docs/om-insights-file-processing/FILE_PROCESSING_CURRENT_STATE.md`

**Local vs production runtime map:** `../ominsights-docs/om-insights-file-processing/FILE_PROCESSING_LOCAL_VS_PROD.md`

The previous root `ARCHITECTURE.md` and `FILE_PROCESSING_DESIGN_DECISION.md`
described aspirational/historical architecture that does not match current
runtime. They have been removed after extracting current truth into the docs
above.

## Key Files

| File | Purpose |
|------|---------|
| `app.py` | Local FastAPI entrypoint |
| `file_processor/lambdas/router/handler.py` | Router Lambda handler |
| `file_processor/lambdas/worker/handler.py` | Worker Lambda handler |
| `file_processor/lambdas/reindex/handler.py` | Reindex Lambda import path (delegates to Worker today) |
| `file_processor/contracts/` | Protocol boundaries for processors, adapters, repositories, and handlers |
| `file_processor/adapters/` | External provider and storage adapters |
| `file_processor/repositories/` | MongoDB persistence with FP domain semantics |
| `file_processor/factories/` | Parser/embedder/object-storage/chunk-index factories |
| `file_processor/bootstrap/` | Config overrides and cold-start validation |
| `file_processor/processing/document_processor.py` | Core 7-step processing pipeline |
| `file_processor/ingestion/gate.py` | Gate validation (duplicates, limits, rate) |
| `file_processor/config/verticals_config.yaml` | Vertical-specific settings |
| `infra/stacks/file_processing_stack.py` | CDK deployment stack |

## Dependency Split

| File | Use |
|------|-----|
| `requirements-runtime.txt` | Docker Lambda image dependencies only |
| `requirements-dev.txt` | Local FastAPI app, tests, CDK, optional OpenAI/LlamaParse |
| `requirements.txt` | Local install entry point that includes `requirements-dev.txt` |

Before a Lambda image release, run `make setup-codeartifact` and `make docker-build`.
The image build uses the configured pip index as a Docker BuildKit secret.
