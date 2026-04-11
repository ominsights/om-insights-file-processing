# File Processing Architecture — OmInsights WorkBench

> **Version:** 2.0.0  
> **Status:** Production-Ready Design  
> **Last Updated:** March 2026  
> **Purpose:** Document processing pipeline for RAG-powered professional tools

---

## Executive Summary

The File Processor transforms uploaded documents into searchable, AI-ready content:

1. **Cost Efficiency** — S3 Vectors (up to 90% cheaper than provisioned vector DBs)
2. **Scalability** — Serverless, pay-per-use, zero infrastructure provisioning
3. **Quality** — LlamaParse for high-fidelity document parsing
4. **Flexibility** — Multi-vertical support without architectural changes

---

## Architecture Overview

```
User Upload → Business Service → SQS → Gate Lambda → Worker Lambda
                   │                                      │
                   ▼                                      ▼
              MongoDB docs                    ┌──────────────────────┐
              (metadata)                      │  S3 Standard (raw)   │
                                              │  S3 Vectors (embed)  │
                                              │  MongoDB (chunks)    │
                                              └──────────────────────┘
```

---

## Storage Architecture

### Dual-Storage Strategy (Cost-Optimized)

| Data Type | Storage | Why |
|-----------|---------|-----|
| Document metadata | MongoDB `documents` | Relational queries, status tracking |
| Chunk text + metadata | MongoDB `document_chunks` | Text retrieval, filtering by user/business |
| Vector embeddings | **S3 Vectors** | 90% cost savings, serverless scaling |
| Raw files | S3 Standard | Durable object storage |
| Extracted text | S3 Standard | Reference/debugging |

### Why S3 Vectors Over MongoDB Atlas Vector Search?

| Factor | MongoDB Atlas Vector | S3 Vectors |
|--------|---------------------|------------|
| **Cost** | ~$57/month (M10 cluster minimum) | Pay-per-use (~$0.0001/query) |
| **Scaling** | Manual cluster upgrades | Automatic, infinite |
| **Provisioning** | Cluster management required | Zero infrastructure |
| **Query Latency** | 10-50ms | 100ms (frequent), <1s (infrequent) |
| **Best For** | High-frequency queries | Cost-sensitive, bursty workloads |

**Decision:** S3 Vectors for OmInsights because:
- Professional users query infrequently (not real-time chat)
- Cost scales with actual usage, not provisioned capacity
- No cluster management overhead
- 100ms latency is acceptable for document search

---

## S3 Bucket Structure

### Standard Bucket: `ominsights-documents`

```
ominsights-documents/
├── uploads/                              # Business Service writes here
│   └── {business_id}/
│       └── {document_id}.{ext}           # Original file (untouched)
│
└── processed/                            # File Processor writes here
    └── {business_id}/
        └── {document_id}/
            ├── extracted.md              # Full extracted text (Markdown)
            ├── metadata.json             # Processing metadata
            └── chunks/                   # Individual chunk text files
                ├── chunk_000.txt
                └── chunk_001.txt
```

### Vector Bucket: `ominsights-vectors` (S3 Vectors)

```
ominsights-vectors/                       # Vector bucket (special type)
└── indexes/
    └── {business_id}/                    # One vector index per business
        └── documents/                    # Vector index name
            ├── chunk_{doc_id}_000        # Vector with metadata
            ├── chunk_{doc_id}_001
            └── ...
```

**Key Design Decisions:**
- **Business-level isolation**: Each business gets its own vector index
- **User filtering via metadata**: Vectors include `user_id` for per-user filtering
- **No cross-business queries**: Privacy by architecture

---

## Processing Pipeline

### High-Level Flow

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                         DOCUMENT PROCESSING PIPELINE                         │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                              │
│  Step 1: DOWNLOAD          Step 2: PARSE             Step 3: CHUNK          │
│  ┌─────────────────┐       ┌─────────────────┐       ┌─────────────────┐   │
│  │ S3.get_object() │──────▶│   LlamaParse    │──────▶│  Header-based   │   │
│  │ Raw PDF/DOCX    │       │  → Markdown     │       │  or Recursive   │   │
│  └─────────────────┘       └─────────────────┘       └────────┬────────┘   │
│                                                               │             │
│  Step 6: UPDATE            Step 5: STORE             Step 4: EMBED         │
│  ┌─────────────────┐       ┌─────────────────┐       ┌────────▼────────┐   │
│  │ MongoDB.update  │◀──────│ S3 Vectors +    │◀──────│  Bedrock Titan  │   │
│  │ status=complete │       │ MongoDB chunks  │       │  v2 (1024-dim)  │   │
│  └─────────────────┘       └─────────────────┘       └─────────────────┘   │
│                                                                              │
└─────────────────────────────────────────────────────────────────────────────┘
```

### Step Details

#### Step 1: Download from S3
- Source: `uploads/{business_id}/{document_id}.{ext}`
- Validates file exists before processing

#### Step 2: Parse with LlamaParse
- **Primary**: LlamaParse API (high-quality Markdown from PDFs)
- **Fallback**: BasicTextParser (PyMuPDF for PDFs, python-docx for DOCX)
- **Output**: Clean Markdown with headers, tables preserved
- **Cost**: ~$0.003/page (LlamaParse), free (fallback)

#### Step 3: Chunk Text
- **Primary Strategy**: Header-based (`## ` splits)
- **Fallback**: Recursive character splitting
- **Config**: `max_chunk_tokens=500`, `overlap_tokens=50`
- **Output**: List of `DocumentChunk` with `start_char`, `end_char`, `heading`

#### Step 4: Generate Embeddings
- **Model**: Amazon Titan Text Embeddings v2
- **Dimensions**: 1024 (default), 512 (cost-optimized), 256 (minimal)
- **Batch Processing**: Up to 25 texts per API call
- **Cost**: ~$0.0001 per 1K tokens

#### Step 5: Store Results
- **MongoDB `document_chunks`**: Text content, metadata, chunk positions
- **S3 Vectors**: Embeddings with filterable metadata
- **S3 Standard**: Extracted text for reference

#### Step 6: Update Status
- MongoDB `documents.status` → `completed`
- Set `chunks_count`, `processed_at`

---

## S3 Vectors Integration

### Vector Index Schema

Each vector stored in S3 Vectors includes:

```json
{
  "id": "chunk_{document_id}_{chunk_index:03d}",
  "vector": [0.123, -0.456, ...],           // 1024 dimensions (Titan v2)
  "metadata": {
    "document_id": "doc_xyz789",
    "business_id": "biz_001",               // FILTERABLE: business isolation
    "user_id": "user_abc123",               // FILTERABLE: user isolation
    "chunk_index": 0,
    "filename": "contract_2024.pdf",
    "document_type": "contract",            // FILTERABLE: type filtering
    "vertical": "legal",                    // FILTERABLE: vertical filtering
    "page_number": 1,
    "heading": "Section 1: Definitions",
    "created_at": "2026-03-01T10:00:00Z"
  }
}
```

### Query Pattern (MCP Server → S3 Vectors)

```python
# Similarity search with business isolation
response = s3vectors_client.query_vectors(
    bucket="ominsights-vectors",
    index_name=f"{business_id}/documents",
    query_vector=query_embedding,
    top_k=10,
    filter={
        "business_id": {"$eq": business_id},
        "user_id": {"$eq": user_id}          # Optional: user-specific search
    }
)
```

### Index Management

| Operation | When | How |
|-----------|------|-----|
| Create Index | First document for business | `create_index(business_id/documents)` |
| Add Vectors | Document processed | `put_vectors(chunks)` |
| Delete Vectors | Document deleted | `delete_vectors(document_id prefix)` |
| Reindex | Embedding model change | Delete all → re-embed → re-add |

---

## Cost Analysis

### Monthly Cost Projection (1,000 Users, 10 docs each)

| Component | MongoDB Atlas | S3 Vectors | Savings |
|-----------|---------------|------------|---------|
| Vector Storage | $57/month (M10) | ~$5/month | 91% |
| Vector Queries | Included | ~$10/month (100K queries) | — |
| S3 Standard | $2/month | $2/month | — |
| LlamaParse | $30/month (10K pages) | $30/month | — |
| Titan Embeddings | $5/month | $5/month | — |
| **Total** | **$94/month** | **$52/month** | **45%** |

### Cost Scaling

| Users | Documents | MongoDB Atlas | S3 Vectors |
|-------|-----------|---------------|------------|
| 100 | 1,000 | $57 | $5 |
| 1,000 | 10,000 | $57 | $15 |
| 10,000 | 100,000 | $200+ (M30) | $50 |
| 100,000 | 1,000,000 | $500+ (M50) | $200 |

**Key Insight**: S3 Vectors scales linearly with usage; MongoDB requires cluster upgrades.

---

## Queue Architecture

### Single Queue (MVP) → Split Later

```
Business Service
       │
       ▼
┌──────────────────────────────────┐
│  SQS: document-processing        │
│  ├── action: parse               │
│  ├── action: reindex             │
│  └── action: delete              │
└──────────────┬───────────────────┘
               │
               ▼
        Gate Lambda
               │
               ▼
       Worker Lambda
```

**Future Split (when needed):**
- `document-parse-queue` — New document processing
- `document-reindex-queue` — Re-embedding on model change
- `document-delete-queue` — Cleanup operations

### SQS Message Format

```json
{
  "action": "parse",
  "document_id": "doc_xyz789",
  "user_id": "user_abc123",
  "business_id": "biz_001",
  "filename": "property_case_2024.pdf",
  "mime_type": "application/pdf",
  "file_size": 1048576,
  "s3_bucket": "ominsights-documents",
  "s3_key": "uploads/biz_001/doc_xyz789.pdf",
  "vertical": "legal",
  "metadata": {
    "tags": ["property", "civil"],
    "folder": "Active Cases",
    "document_type": "case_file"
  }
}
```

---

## Gate Lambda (Validation)

### Checks Performed

| Check | Action on Fail | Reason |
|-------|----------------|--------|
| Document exists in MongoDB | `reject` | Invalid message |
| Status not `processing`/`completed` | `skip` | Already handled |
| Storage limit not exceeded | `reject` | User over quota |
| File exists in S3 | `reject` | Missing file |
| Rate limit (concurrent) | `requeue` | Too many in flight |

### Gate Result Actions

```python
class GateResult:
    action: str      # "process" | "skip" | "reject" | "requeue"
    reason: str      # Human-readable reason
    document_id: str
```

---

## Embedding Strategy

### Titan v2 Configuration

```yaml
bedrock:
  model_id: "amazon.titan-embed-text-v2:0"
  dimensions: 1024          # Options: 256, 512, 1024
  normalize: true           # L2 normalization for cosine similarity
  batch_size: 25            # Max texts per API call
```

### Dimension Trade-offs

| Dimensions | Quality | Storage Cost | Query Speed | Use Case |
|------------|---------|--------------|-------------|----------|
| 256 | Good | Lowest | Fastest | High-volume, cost-sensitive |
| 512 | Better | Medium | Fast | Balanced |
| 1024 | Best | Highest | Standard | Quality-first (default) |

**Recommendation**: Start with 1024, drop to 512 if costs become concern.

### Batch Embedding

```python
# Efficient batch embedding
texts = [chunk.content for chunk in chunks]
embeddings = bedrock_adapter.embed_batch(
    texts=texts,
    model_id="amazon.titan-embed-text-v2:0",
    dimensions=1024
)
```

---

## Chunking Strategy

### Header-Based (Primary)

Best for structured documents (legal contracts, reports):

```markdown
## Section 1: Definitions
Content here becomes chunk 0...

## Section 2: Terms
Content here becomes chunk 1...
```

**Config:**
- Split on `## ` (H2 headers)
- If section > 750 tokens, sub-chunk recursively
- Preserve heading in chunk metadata

### Recursive (Fallback)

For unstructured documents without headers:

```python
chunker = DocumentChunker(
    max_chunk_tokens=500,
    overlap_tokens=50,
    strategy="recursive"
)
```

**Behavior:**
- Split by token count
- 50-token overlap for context continuity
- Track `start_char`/`end_char` for source mapping

---

## Multi-Vertical Support

### Vertical-Agnostic Design

The file processor is **vertical-agnostic** — it processes documents the same way regardless of whether the user is a lawyer, CA, or consultant.

| Component | Vertical-Specific? | Notes |
|-----------|-------------------|-------|
| Parsing | No | LlamaParse handles all document types |
| Chunking | No | Header-based works for all |
| Embedding | No | Same Titan model for all |
| Storage | No | Same S3/MongoDB structure |
| Filtering | **Yes** | `vertical` in metadata enables filtering |

### How Verticals Work

1. **Upload**: User's `vertical` (from profile) attached to document metadata
2. **Processing**: Vertical stored in chunk metadata
3. **Search**: MCP Server can filter by vertical if needed
4. **Tools**: Vertical-specific tools filter by `document_type` or `vertical`

### Adding a New Vertical

Zero code changes required:
1. Add vertical value to user profile (`vertical: "healthcare"`)
2. Documents automatically tagged with new vertical
3. Create vertical-specific tools in MCP Server (optional)

---

## Error Handling & Retry Strategy

### Failure Modes

| Failure | Detection | Recovery |
|---------|-----------|----------|
| LlamaParse API down | Exception | Fallback to BasicTextParser |
| Bedrock throttling | `ThrottlingException` | Exponential backoff (3 retries) |
| S3 Vectors write fail | Exception | Retry with backoff, then DLQ |
| MongoDB write fail | Exception | Retry, then mark `status=failed` |
| Invalid file format | Parser exception | Mark `status=failed`, notify user |

### Dead Letter Queue (DLQ)

```
document-processing-queue
         │
         │ (3 failures)
         ▼
document-processing-dlq
         │
         ▼
   CloudWatch Alarm → SNS → Ops Team
```

### Idempotency

All operations are idempotent:
- Re-processing deletes existing chunks before inserting
- S3 Vectors `put_vectors` overwrites existing vectors
- MongoDB updates use `$set` (not `$push`)

---

## Observability

### Structured Logging

All components use `StructuredLogger` with consistent fields:

```python
logger.info(
    "Document processed",
    component="DocumentProcessor",
    document_id="doc_xyz789",
    business_id="biz_001",
    chunks_count=45,
    latency_ms=2500
)
```

### Key Metrics (CloudWatch)

| Metric | Description | Alarm Threshold |
|--------|-------------|-----------------|
| `DocumentsProcessed` | Count per minute | — |
| `ProcessingLatency` | P95 latency | > 30s |
| `ProcessingErrors` | Error count | > 5/min |
| `DLQDepth` | Messages in DLQ | > 0 |
| `EmbeddingLatency` | Bedrock API latency | > 5s |
| `S3VectorsWriteLatency` | Vector write latency | > 2s |

### Langfuse Integration

For LLM observability (parsing quality, embedding costs):

```python
from langfuse import Langfuse

langfuse = Langfuse()
trace = langfuse.trace(name="document_processing", user_id=user_id)
trace.span(name="llamaparse", input={"filename": filename})
trace.span(name="embedding", input={"chunks": len(chunks)})
```

---

## Migration Strategy

### Phase 1: Dual-Write (Current → S3 Vectors)

```
Worker Lambda
     │
     ├──▶ MongoDB document_chunks (existing)
     │
     └──▶ S3 Vectors (new, parallel write)
```

- Both stores receive embeddings
- MCP Server reads from MongoDB (no change)
- Validate S3 Vectors data quality

### Phase 2: Dual-Read (Validation)

```
MCP Server
     │
     ├──▶ MongoDB (primary)
     │
     └──▶ S3 Vectors (shadow, compare results)
```

- Compare search results between stores
- Log discrepancies for analysis
- Build confidence in S3 Vectors

### Phase 3: Cutover

```
MCP Server
     │
     └──▶ S3 Vectors (primary)

Worker Lambda
     │
     └──▶ S3 Vectors only (stop MongoDB writes)
```

- Switch MCP Server to S3 Vectors
- Stop writing embeddings to MongoDB
- Keep MongoDB for text/metadata only

### Phase 4: Cleanup

- Remove `embedding` field from MongoDB `document_chunks`
- Reduce MongoDB storage costs
- Archive old embedding data

---

## Future Scalability

### Scaling Dimensions

| Dimension | Current Design | Future Enhancement |
|-----------|----------------|-------------------|
| **Users** | 1K | 100K+ (no changes needed) |
| **Documents** | 10K | 1M+ (S3 Vectors scales automatically) |
| **Verticals** | 3 | Unlimited (metadata-based) |
| **File Types** | PDF, DOCX, TXT | Add parsers (images, audio) |
| **Languages** | English | Multi-lingual (Titan supports 100+) |

### Planned Enhancements

#### 1. Image/OCR Support
```python
class ImageParser(ParserInterface):
    """Extract text from images using Textract or Bedrock."""
    def parse(self, file_bytes: bytes, filename: str) -> str:
        # Use AWS Textract for OCR
        # Or Bedrock Claude for image understanding
        pass
```

#### 2. Audio Transcription
```python
class AudioParser(ParserInterface):
    """Transcribe audio using Amazon Transcribe."""
    def parse(self, file_bytes: bytes, filename: str) -> str:
        # Use Amazon Transcribe
        pass
```

#### 3. Hybrid Search (Semantic + Keyword)
```python
# Future: Combine S3 Vectors (semantic) with OpenSearch (keyword)
results = hybrid_search(
    query=query,
    semantic_weight=0.7,
    keyword_weight=0.3
)
```

#### 4. Incremental Re-indexing
```python
# Future: Only re-embed changed chunks
def reindex_document(document_id: str, changed_pages: List[int]):
    # Delete only affected chunks
    # Re-parse only changed pages
    # Re-embed only new chunks
    pass
```

---

## Configuration Reference

### document_worker_config.yaml

```yaml
# MongoDB
mongodb:
  database: "ominsights"
  default_uri: "${MONGODB_URI}"

# S3 Standard (raw files, extracted text)
s3:
  documents_bucket: "ominsights-documents"
  region: "us-east-1"

# S3 Vectors (embeddings)
s3_vectors:
  bucket: "ominsights-vectors"
  region: "us-east-1"
  index_prefix: "indexes"

# Bedrock (embeddings)
bedrock:
  model_id: "amazon.titan-embed-text-v2:0"
  dimensions: 1024
  region: "us-east-1"

# LlamaParse
llamaparse:
  api_key: "${LLAMAPARSE_API_KEY}"
  result_type: "markdown"

# Chunking
chunking:
  strategy: "header_based"
  max_chunk_tokens: 500
  overlap_tokens: 50

# Processing limits
limits:
  max_concurrent_per_user: 5
  storage_limit_mb: 500
  document_limit: 100
```

---

## Code Structure

### Target Directory Layout

```
file_processor/
├── config/
│   └── processing_lambdas_config/
│       └── document_worker_config.yaml     # ALL config values
│
├── data_formatters/
│   └── processors/
│       └── document/
│           ├── parser_interface.py          # LlamaParse + BasicText parsers
│           ├── chunker.py                   # Header-based + recursive chunking
│           └── document_processor.py        # Core pipeline orchestration
│
├── model/
│   └── document_models.py                   # Pydantic models (SQS, chunks, results)
│
├── services/
│   ├── impl/
│   │   ├── document_gate_service.py         # Gate validation
│   │   └── document_worker_service_impl.py  # Worker orchestration
│   └── vector_store/
│       ├── vector_store_interface.py        # Abstract interface
│       ├── s3_vectors_store.py              # S3 Vectors implementation
│       └── mongodb_vector_store.py          # MongoDB fallback (migration)
│
├── src/
│   └── processing_lambdas/
│       └── document/
│           ├── container.py                 # DI container
│           └── document_lambda.py           # Lambda handler
│
└── shared_layer/
    └── aws/
        └── adapters/
            ├── s3_adapter.py                # S3 Standard operations
            ├── s3_vectors_adapter.py        # S3 Vectors operations (NEW)
            └── bedrock_adapter.py           # Titan embeddings
```

### Key Interfaces

```python
# services/vector_store/vector_store_interface.py
from abc import ABC, abstractmethod
from typing import List, Dict, Any

class VectorStoreInterface(ABC):
    """Abstract interface for vector storage backends."""
    
    @abstractmethod
    async def store_vectors(
        self,
        vectors: List[Dict[str, Any]],
        index_name: str
    ) -> None:
        """Store vectors with metadata."""
        pass
    
    @abstractmethod
    async def query_vectors(
        self,
        query_vector: List[float],
        index_name: str,
        top_k: int = 10,
        filter: Dict[str, Any] = None
    ) -> List[Dict[str, Any]]:
        """Query similar vectors."""
        pass
    
    @abstractmethod
    async def delete_vectors(
        self,
        vector_ids: List[str],
        index_name: str
    ) -> None:
        """Delete vectors by ID."""
        pass
```

---

## Service Responsibilities

### What File Processor Does

| Responsibility | Owner |
|----------------|-------|
| Download raw file from S3 | ✅ File Processor |
| Parse document to text | ✅ File Processor |
| Chunk text into segments | ✅ File Processor |
| Generate embeddings | ✅ File Processor |
| Store vectors in S3 Vectors | ✅ File Processor |
| Store chunk text in MongoDB | ✅ File Processor |
| Update document status | ✅ File Processor |
| Write extracted text to S3 | ✅ File Processor |

### What File Processor Does NOT Do

| Responsibility | Owner |
|----------------|-------|
| Validate file type/size | Business Service |
| Generate document_id | Business Service |
| Upload raw file to S3 | Business Service |
| Insert initial document record | Business Service |
| Send SQS message | Business Service |
| Query vectors for search | MCP Server |
| Return search results to user | MCP Server |

---

## Summary

This architecture delivers:

1. **90% cost reduction** via S3 Vectors vs provisioned vector DBs
2. **Zero infrastructure management** — fully serverless
3. **Linear cost scaling** — pay only for what you use
4. **Multi-vertical support** — no code changes for new verticals
5. **High-quality parsing** — LlamaParse for professional documents
6. **Future-proof** — easy to add new file types, languages, search modes

The design prioritizes OmInsights' target users: cost-conscious professionals who query infrequently but expect high-quality results.

---

*Document Status: READY FOR IMPLEMENTATION*
