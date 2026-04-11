# File Processing Service - Design Decision Document

## Executive Summary

This document outlines the architectural decisions for OmInsights File Processing Service.
It covers technology choices, tradeoffs, costs, and alignment with OmInsights patterns.

**Target Audience**: Founders, Technical Leads
**Decision Required**: Approve design before implementation

---

## Table of Contents

1. [Business Context](#1-business-context)
2. [Architecture Overview](#2-architecture-overview)
3. [Decision 1: LlamaIndex vs Custom Pipeline](#3-decision-1-llamaindex-vs-custom-pipeline)
4. [Decision 2: LlamaParse vs Other Parsers](#4-decision-2-llamaparse-vs-other-parsers)
5. [Decision 3: Vector Store Strategy](#5-decision-3-vector-store-strategy)
6. [Decision 4: Lambda Architecture](#6-decision-4-lambda-architecture)
7. [Decision 5: Embedding Model](#7-decision-5-embedding-model)
8. [Cost Analysis](#8-cost-analysis)
9. [OmInsights Pattern Alignment](#9-ominsights-pattern-alignment)
10. [Implementation Phases](#10-implementation-phases)
11. [Risks & Mitigations](#11-risks--mitigations)

---

## 1. Business Context

### What OmInsights Does

OmInsights is an AI-powered professional intelligence platform for:
- **Legal professionals**: Lawyers, paralegals, legal consultants
- **CA/Accounting professionals**: Chartered Accountants, auditors, tax consultants
- **Consultants**: Business consultants, advisors

### Document Types We Handle

| Vertical | Document Types | Characteristics |
|----------|---------------|----------------|
| Legal | Contracts, Court Orders, Agreements, Legal Notices | Structured sections, clauses, articles |
| CA/Accounting | Balance Sheets, Tax Returns, Audit Reports | Tables, financial data, numbers |
| Consulting | Reports, Proposals, Analysis Documents | Mixed content, charts |

### Scale Expectations (Year 1)

| Metric | Free Tier | Pro Tier | Total |
|--------|-----------|----------|-------|
| Users | 1,000 | 200 | 1,200 |
| Docs/User/Month | 10 | 50 | - |
| Total Docs/Month | 10,000 | 10,000 | 20,000 |
| Avg Doc Size | 2MB | 5MB | - |
| Avg Pages/Doc | 15 | 30 | - |
| Chunks/Doc | 20 | 50 | - |
| Total Chunks/Month | 200,000 | 500,000 | 700,000 |

---

## 2. Architecture Overview

### Your Original Intent (Confirmed)

```
User Upload → Business Service → S3 (raw file) → SQS (metadata)
                                                      ↓
                                              Router Lambda
                                              (validates: duplicates, limits, file exists)
                                                      ↓
                                              Worker SQS
                                                      ↓
                                              Worker Lambda
                                              (LlamaIndex: parse → chunk → embed)
                                                      ↓
                                              S3 Vectors (cost-efficient, pluggable)
                                                      ↓
                                              MCP Server (queries vectors)
```

### Proposed Architecture

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                         FILE PROCESSING SERVICE                              │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                              │
│  S3 Event → SQS → Router Lambda → Worker SQS → Worker Lambda → Vector Store │
│                        │                            │                        │
│                   Gate Checks              Parse → Chunk → Embed → Store    │
│                   • Duplicates                                               │
│                   • Limits                                                   │
│                   • File exists                                              │
│                                                                              │
│  Technology Stack:                                                           │
│  ├── Framework: LlamaIndex (orchestration + pluggability)                   │
│  ├── Parser: LlamaParse (best for legal/financial docs)                     │
│  ├── Chunker: LlamaIndex SemanticChunker                                    │
│  ├── Embedder: Amazon Bedrock Titan v2 (1024-dim)                           │
│  └── Vector Store: S3 Vectors (primary) + MongoDB (metadata)                │
│                                                                              │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## 3. Decision 1: LlamaIndex vs Custom Pipeline

### Options

| Option | Description |
|--------|-------------|
| **A: LlamaIndex Framework** | Use LlamaIndex for orchestration, chunking, vector store abstraction |
| **B: Custom Pipeline** | Build everything ourselves (current approach) |
| **C: Hybrid** | LlamaIndex for abstractions, custom code for OmInsights-specific logic |

### Comparison

| Criteria | LlamaIndex (A) | Custom (B) | Hybrid (C) |
|----------|---------------|------------|------------|
| **Development Speed** | ⭐⭐⭐⭐⭐ Fast | ⭐⭐ Slow | ⭐⭐⭐⭐ Good |
| **Maintainability** | ⭐⭐⭐⭐⭐ Community maintained | ⭐⭐ We maintain everything | ⭐⭐⭐⭐ Best of both |
| **Pluggability** | ⭐⭐⭐⭐⭐ Built-in | ⭐⭐⭐ Must build ourselves | ⭐⭐⭐⭐⭐ Excellent |
| **Control** | ⭐⭐⭐ Framework constraints | ⭐⭐⭐⭐⭐ Full control | ⭐⭐⭐⭐ Good control |
| **Learning Curve** | ⭐⭐⭐ Need to learn framework | ⭐⭐⭐⭐⭐ Our code | ⭐⭐⭐ Moderate |
| **Debugging** | ⭐⭐⭐ Framework abstractions | ⭐⭐⭐⭐⭐ Direct | ⭐⭐⭐⭐ Good |
| **Future Features** | ⭐⭐⭐⭐⭐ Community adds | ⭐⭐ We build | ⭐⭐⭐⭐ Leverage community |

### Recommendation: **Option C - Hybrid**

**Why Hybrid?**
1. Use LlamaIndex's vector store abstractions (pluggability you wanted)
2. Use LlamaIndex's chunking strategies (maintained, tested)
3. Keep our Protocol-based architecture (OmInsights patterns)
4. Wrap LlamaIndex components in our Protocols (testable, swappable)

### Tradeoffs

| Tradeoff | Impact | Mitigation |
|----------|--------|------------|
| LlamaIndex dependency | Tied to their release cycle | Pin versions, wrap in Protocols |
| Learning curve | Team needs to learn LlamaIndex | Good documentation, common framework |
| Abstraction overhead | Slight performance cost | Negligible for our scale |

### Caveats

- LlamaIndex updates frequently - pin versions in requirements.txt
- Some LlamaIndex features are experimental - use stable APIs only
- S3 Vectors integration may not exist yet - we'll build adapter

---

## 4. Decision 2: LlamaParse vs Other Parsers

### Options

| Option | Description | Cost |
|--------|-------------|------|
| **A: LlamaParse** | LlamaIndex team's parsing API | $0.003/page |
| **B: PyMuPDF** | Open source, local | Free |
| **C: Unstructured.io** | Open source + hosted | Free / $0.01/page |
| **D: Amazon Textract** | AWS OCR service | $0.0015/page |

### Comparison for Legal/Financial Documents

| Criteria | LlamaParse | PyMuPDF | Unstructured | Textract |
|----------|------------|---------|--------------|----------|
| **Table Extraction** | ⭐⭐⭐⭐⭐ Excellent | ⭐⭐ Poor | ⭐⭐⭐⭐ Good | ⭐⭐⭐⭐⭐ Excellent |
| **Structure Preservation** | ⭐⭐⭐⭐⭐ Excellent | ⭐⭐⭐ OK | ⭐⭐⭐⭐ Good | ⭐⭐⭐ OK |
| **Markdown Output** | ⭐⭐⭐⭐⭐ Native | ⭐⭐ Manual | ⭐⭐⭐⭐ Good | ⭐⭐ Manual |
| **Legal Doc Quality** | ⭐⭐⭐⭐⭐ Best | ⭐⭐⭐ OK | ⭐⭐⭐⭐ Good | ⭐⭐⭐ OK |
| **Speed** | ⭐⭐⭐ API latency | ⭐⭐⭐⭐⭐ Fast | ⭐⭐⭐⭐ Good | ⭐⭐⭐ API latency |
| **Cost (20K docs/mo)** | ~$900/mo | $0 | $0-$3000 | ~$450/mo |

### Recommendation: **LlamaParse (Primary) + PyMuPDF (Fallback)**

**Why LlamaParse?**
1. Best quality for legal/financial documents (your core verticals)
2. Native Markdown output preserves structure for chunking
3. Excellent table extraction (critical for CA documents)
4. LlamaIndex integration is seamless

**Why PyMuPDF Fallback?**
1. Free fallback if LlamaParse API is down
2. Good enough for simple documents
3. No external dependency for basic cases

### Cost Analysis (LlamaParse)

| Scale | Docs/Month | Avg Pages | Total Pages | Cost/Month |
|-------|------------|-----------|-------------|------------|
| Year 1 | 20,000 | 20 | 400,000 | $1,200 |
| Year 2 | 50,000 | 25 | 1,250,000 | $3,750 |
| Year 3 | 100,000 | 30 | 3,000,000 | $9,000 |

### Tradeoffs

| Tradeoff | Impact | Mitigation |
|----------|--------|------------|
| API cost | $1,200/mo at scale | Worth it for quality; fallback for simple docs |
| API dependency | Single point of failure | PyMuPDF fallback |
| Latency | 2-5 sec/doc | Async processing, acceptable for batch |

### Caveats

- LlamaParse has rate limits (check current limits)
- Large documents (100+ pages) may timeout - chunk uploads
- API key management required

---

## 5. Decision 3: Vector Store Strategy

### Options

| Option | Description | Cost (1M vectors) |
|--------|-------------|-------------------|
| **A: S3 Vectors** | AWS native, new service | ~$0.10/month |
| **B: MongoDB Atlas** | Current approach | ~$60-200/month |
| **C: Pinecone** | Managed vector DB | ~$70/month |
| **D: Qdrant** | Self-hosted | ~$50/month (EC2) |
| **E: Hybrid** | S3 Vectors + MongoDB metadata | ~$10/month |

### Comparison

| Criteria | S3 Vectors | MongoDB Atlas | Pinecone | Qdrant |
|----------|------------|---------------|----------|--------|
| **Cost** | ⭐⭐⭐⭐⭐ Cheapest | ⭐⭐ Expensive | ⭐⭐⭐ Moderate | ⭐⭐⭐⭐ Cheap |
| **AWS Native** | ⭐⭐⭐⭐⭐ Yes | ⭐⭐⭐ No | ⭐⭐⭐ No | ⭐⭐ No |
| **Scalability** | ⭐⭐⭐⭐⭐ Unlimited | ⭐⭐⭐⭐ Good | ⭐⭐⭐⭐⭐ Excellent | ⭐⭐⭐⭐ Good |
| **Query Speed** | ⭐⭐⭐⭐ Good | ⭐⭐⭐⭐ Good | ⭐⭐⭐⭐⭐ Fastest | ⭐⭐⭐⭐ Good |
| **Maturity** | ⭐⭐ Preview | ⭐⭐⭐⭐⭐ Mature | ⭐⭐⭐⭐⭐ Mature | ⭐⭐⭐⭐ Good |
| **Filtering** | ⭐⭐⭐⭐ Good | ⭐⭐⭐⭐⭐ Excellent | ⭐⭐⭐⭐⭐ Excellent | ⭐⭐⭐⭐ Good |

### Recommendation: **Option E - Hybrid (S3 Vectors + MongoDB)**

**Strategy:**
```
┌─────────────────────────────────────────────────────────────────────────────┐
│                         HYBRID VECTOR STORE STRATEGY                         │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                              │
│  S3 Vectors (Primary)                    MongoDB (Metadata Only)            │
│  ├── Vector embeddings                   ├── Document metadata              │
│  ├── Vector search/similarity            ├── Chunk text content             │
│  └── Filtering by metadata               ├── User/business ownership        │
│                                          └── Status tracking                │
│                                                                              │
│  Query Flow:                                                                 │
│  1. MCP Server queries S3 Vectors for similar chunks                        │
│  2. S3 Vectors returns chunk IDs + scores                                   │
│  3. MCP Server fetches full text from MongoDB by chunk IDs                  │
│                                                                              │
└─────────────────────────────────────────────────────────────────────────────┘
```

**Why Hybrid?**
1. **90% cost savings** - S3 Vectors is dramatically cheaper
2. **MongoDB for what it's good at** - metadata, text, relationships
3. **S3 Vectors for what it's good at** - vector similarity search
4. **AWS native** - no external dependencies, IAM integration

### Cost Comparison (Year 1: 8.4M vectors)

| Approach | Monthly Cost | Annual Cost |
|----------|--------------|-------------|
| MongoDB Atlas (M10) | $60 | $720 |
| MongoDB Atlas (M30 for vectors) | $200 | $2,400 |
| Pinecone Starter | $70 | $840 |
| **S3 Vectors + MongoDB (M10)** | **$10** | **$120** |

### Tradeoffs

| Tradeoff | Impact | Mitigation |
|----------|--------|------------|
| S3 Vectors is in preview | May have bugs/changes | Start with MongoDB, migrate when GA |
| Two-hop query | Slight latency | Acceptable for our use case |
| New service learning | Team needs to learn | Good AWS documentation |

### Caveats

- S3 Vectors SDK is in preview (expected GA: 2025)
- Need to build adapter since LlamaIndex may not have S3 Vectors integration yet
- Migration from MongoDB → S3 Vectors requires careful planning

### Migration Plan

| Phase | Timeline | What Happens |
|-------|----------|-------------|
| Phase 1 | Now | MongoDB primary, S3 Vectors stub (logs only) |
| Phase 2 | S3 Vectors GA | Dual-write to both stores |
| Phase 3 | +1 month | Dual-read, validate S3 Vectors results |
| Phase 4 | +2 months | S3 Vectors primary, MongoDB metadata only |

---

## 6. Decision 4: Lambda Architecture

### Options

| Option | Description |
|--------|-------------|
| **A: Single Lambda** | One Lambda does gate + processing (current) |
| **B: Router + Worker** | Separate Lambdas for validation and processing |
| **C: Step Functions** | AWS orchestration with multiple Lambdas |

### Comparison

| Criteria | Single Lambda | Router + Worker | Step Functions |
|----------|---------------|-----------------|----------------|
| **Simplicity** | ⭐⭐⭐⭐⭐ Simple | ⭐⭐⭐⭐ Moderate | ⭐⭐⭐ Complex |
| **Error Isolation** | ⭐⭐ Poor | ⭐⭐⭐⭐⭐ Excellent | ⭐⭐⭐⭐⭐ Excellent |
| **Scaling** | ⭐⭐⭐ OK | ⭐⭐⭐⭐⭐ Independent | ⭐⭐⭐⭐⭐ Best |
| **Cost** | ⭐⭐⭐⭐⭐ Cheapest | ⭐⭐⭐⭐ Slightly more | ⭐⭐⭐ Most expensive |
| **Debugging** | ⭐⭐⭐⭐ Easy | ⭐⭐⭐⭐ Good | ⭐⭐⭐ More complex |
| **Retry Logic** | ⭐⭐⭐ Manual | ⭐⭐⭐⭐ SQS handles | ⭐⭐⭐⭐⭐ Built-in |

### Recommendation: **Option B - Router + Worker**

**Architecture:**
```
┌─────────────────────────────────────────────────────────────────────────────┐
│                         ROUTER + WORKER ARCHITECTURE                         │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                              │
│  S3 Upload Event                                                             │
│       │                                                                      │
│       ▼                                                                      │
│  ┌─────────────┐                                                            │
│  │  Input SQS  │  ← Business Service sends metadata here                    │
│  └──────┬──────┘                                                            │
│         │                                                                    │
│         ▼                                                                    │
│  ┌─────────────────────────────────────┐                                    │
│  │         ROUTER LAMBDA               │                                    │
│  │  • Validate message format          │  ← Fast, cheap, stateless          │
│  │  • Check duplicates (MongoDB)       │                                    │
│  │  • Check storage limits             │                                    │
│  │  • Check rate limits                │                                    │
│  │  • Verify S3 file exists            │                                    │
│  └──────┬──────────────────────────────┘                                    │
│         │                                                                    │
│         │ If valid                                                           │
│         ▼                                                                    │
│  ┌─────────────┐                                                            │
│  │  Worker SQS │  ← Decouples router from worker                            │
│  └──────┬──────┘                                                            │
│         │                                                                    │
│         ▼                                                                    │
│  ┌─────────────────────────────────────┐                                    │
│  │         WORKER LAMBDA               │                                    │
│  │  • Download from S3                 │  ← Heavy processing                │
│  │  • Parse (LlamaParse)               │                                    │
│  │  • Chunk (LlamaIndex)               │                                    │
│  │  • Embed (Bedrock Titan)            │                                    │
│  │  • Store (S3 Vectors + MongoDB)     │                                    │
│  └─────────────────────────────────────┘                                    │
│                                                                              │
└─────────────────────────────────────────────────────────────────────────────┘
```

**Why Router + Worker?**
1. **Error isolation** - Gate failures don't affect processing queue
2. **Independent scaling** - Router is fast, Worker is slow
3. **Better retry** - SQS handles retries between lambdas
4. **Cleaner code** - Single responsibility per Lambda
5. **Cost optimization** - Router can be small (128MB), Worker needs more (1GB+)

### Lambda Specifications

| Lambda | Memory | Timeout | Concurrency | Purpose |
|--------|--------|---------|-------------|----------|
| Router | 256 MB | 30 sec | 100 | Gate checks |
| Worker | 1024 MB | 5 min | 20 | Processing |

### Tradeoffs

| Tradeoff | Impact | Mitigation |
|----------|--------|------------|
| More infrastructure | Two Lambdas + extra SQS | CDK handles it |
| Message passing | Slight latency | Negligible |
| More monitoring | Two Lambda dashboards | CloudWatch unified |

### Caveats

- Worker Lambda timeout (5 min) may not be enough for very large documents
- Consider Step Functions if we need longer processing (15+ min)
- SQS visibility timeout must be > Lambda timeout

---

## 7. Decision 5: Embedding Model

### Options

| Option | Dimensions | Cost (1M tokens) | Provider |
|--------|------------|------------------|----------|
| **A: Bedrock Titan v2** | 1024 | $0.02 | AWS |
| **B: OpenAI text-embedding-3-small** | 1536 | $0.02 | OpenAI |
| **C: OpenAI text-embedding-3-large** | 3072 | $0.13 | OpenAI |
| **D: Cohere embed-v3** | 1024 | $0.10 | Cohere |

### Comparison

| Criteria | Titan v2 | OpenAI Small | OpenAI Large | Cohere |
|----------|----------|--------------|--------------|--------|
| **Quality** | ⭐⭐⭐⭐ Good | ⭐⭐⭐⭐ Good | ⭐⭐⭐⭐⭐ Best | ⭐⭐⭐⭐⭐ Excellent |
| **Cost** | ⭐⭐⭐⭐⭐ Cheapest | ⭐⭐⭐⭐⭐ Cheap | ⭐⭐⭐ Expensive | ⭐⭐⭐ Moderate |
| **AWS Native** | ⭐⭐⭐⭐⭐ Yes | ⭐⭐ No | ⭐⭐ No | ⭐⭐ No |
| **Latency** | ⭐⭐⭐⭐⭐ Low | ⭐⭐⭐⭐ Good | ⭐⭐⭐⭐ Good | ⭐⭐⭐⭐ Good |
| **Storage Size** | ⭐⭐⭐⭐ 1024-dim | ⭐⭐⭐ 1536-dim | ⭐⭐ 3072-dim | ⭐⭐⭐⭐ 1024-dim |

### Recommendation: **Bedrock Titan v2**

**Why Titan v2?**
1. **AWS native** - No external API keys, IAM integration
2. **Cost effective** - Cheapest option
3. **Good quality** - Sufficient for document search
4. **Lower dimensions** - Smaller storage footprint
5. **Already integrated** - We have BedrockEmbeddingAdapter

### Cost Analysis (Year 1)

| Metric | Value |
|--------|-------|
| Docs/month | 20,000 |
| Avg tokens/doc | 10,000 |
| Total tokens/month | 200M |
| Cost/month | $4 |
| Annual cost | $48 |

### Tradeoffs

| Tradeoff | Impact | Mitigation |
|----------|--------|------------|
| Not the highest quality | Slightly lower recall | Good enough for our use case |
| AWS lock-in | Tied to Bedrock | Can swap via Protocol interface |

### Caveats

- Bedrock has regional availability - ensure us-east-1
- Batch embedding has limits - chunk requests appropriately
- Monitor for quality issues - can upgrade to OpenAI if needed

---

## 8. Cost Analysis

### Monthly Cost Breakdown (Year 1 Scale: 20K docs/month)

| Component | Service | Cost/Month | Notes |
|-----------|---------|------------|-------|
| **Parsing** | LlamaParse | $1,200 | 400K pages × $0.003 |
| **Embedding** | Bedrock Titan | $4 | 200M tokens × $0.02/1M |
| **Vector Store** | S3 Vectors | $1 | 8.4M vectors |
| **Metadata Store** | MongoDB Atlas M10 | $60 | Shared with Business Service |
| **Lambda (Router)** | AWS Lambda | $5 | 20K invocations |
| **Lambda (Worker)** | AWS Lambda | $50 | 20K invocations × 1GB × 60s |
| **SQS** | AWS SQS | $2 | 40K messages |
| **S3 Storage** | AWS S3 | $10 | 40GB raw files |
| **Total** | | **$1,332/month** | |

### Cost Comparison: Current vs Proposed

| Component | Current (MongoDB vectors) | Proposed (S3 Vectors) | Savings |
|-----------|--------------------------|----------------------|----------|
| Vector Storage | $200/month (M30) | $1/month | 99.5% |
| Total Monthly | $1,531 | $1,332 | 13% |
| Annual | $18,372 | $15,984 | $2,388 |

### Cost at Scale (Year 3: 100K docs/month)

| Component | Cost/Month |
|-----------|------------|
| Parsing (LlamaParse) | $9,000 |
| Embedding (Bedrock) | $20 |
| Vector Store (S3 Vectors) | $5 |
| MongoDB Atlas M30 | $200 |
| Lambda + SQS | $300 |
| S3 Storage | $100 |
| **Total** | **$9,625/month** |

### Cost Optimization Opportunities

| Optimization | Potential Savings | Complexity |
|--------------|-------------------|------------|
| PyMuPDF for simple docs | 30-50% on parsing | Low |
| Reserved Bedrock capacity | 20% on embeddings | Low |
| Smaller embedding dimensions (512) | 50% on storage | Medium |
| Batch processing during off-peak | 10-20% on Lambda | Medium |

---

## 9. OmInsights Pattern Alignment

### Following Existing Patterns

Based on Context Engine and MCP Server architecture:

| Pattern | How We Apply It |
|---------|-----------------|
| **Protocol-based interfaces** | `VectorStoreProtocol`, `ParserProtocol`, `ChunkerProtocol` |
| **Dependency Injection** | `FileProcessorContainer` extends `CoreContainer` |
| **Structured Logging** | `StructuredLogger` with consistent fields |
| **Exception Handling** | `OmInsightsException` base class |
| **Config Management** | YAML config files, environment variables |
| **Repository Pattern** | `DocumentChunkRepository`, `VectorStoreRepository` |

### Code Structure (Aligned with Context Engine)

```
file_processor/
├── config/
│   └── file_processor_config.yaml
│
├── core/
│   ├── interfaces.py              # Protocol definitions
│   └── phases.py                  # Processing phase protocols
│
├── di/
│   └── file_processor_container.py
│
├── models/
│   ├── document.py
│   ├── chunk.py
│   └── processing_result.py
│
├── service/
│   ├── parser/
│   │   ├── parser_protocol.py
│   │   ├── llamaparse_parser.py
│   │   └── pymupdf_parser.py
│   │
│   ├── chunker/
│   │   ├── chunker_protocol.py
│   │   └── llamaindex_chunker.py
│   │
│   ├── embedder/
│   │   ├── embedder_protocol.py
│   │   └── bedrock_embedder.py
│   │
│   └── vector_store/
│       ├── vector_store_protocol.py
│       ├── s3_vectors_store.py
│       └── mongodb_vector_store.py
│
├── handlers/
│   ├── router_handler.py
│   └── worker_handler.py
│
└── shared_layer/                  # Copied from other services
```

### Key Interfaces

```python
# core/interfaces.py
from typing import Protocol, List
from models.document import Document
from models.chunk import Chunk

class ParserProtocol(Protocol):
    """Parse documents to text."""
    async def parse(self, file_bytes: bytes, filename: str) -> str: ...

class ChunkerProtocol(Protocol):
    """Chunk text into segments."""
    async def chunk(self, text: str, metadata: dict) -> List[Chunk]: ...

class EmbedderProtocol(Protocol):
    """Generate embeddings for text."""
    async def embed(self, texts: List[str]) -> List[List[float]]: ...

class VectorStoreProtocol(Protocol):
    """Store and query vectors."""
    async def store(self, chunks: List[Chunk], embeddings: List[List[float]]) -> None: ...
    async def query(self, embedding: List[float], top_k: int) -> List[Chunk]: ...
    async def delete(self, document_id: str) -> None: ...
```

---

## 10. Implementation Phases

### Phase 1: Foundation (Week 1-2)

| Task | Description | Deliverable |
|------|-------------|-------------|
| 1.1 | Set up project structure | Aligned with OmInsights patterns |
| 1.2 | Create Protocol interfaces | `ParserProtocol`, `ChunkerProtocol`, etc. |
| 1.3 | Set up DI container | `FileProcessorContainer` |
| 1.4 | Implement PyMuPDF parser | Free fallback parser |
| 1.5 | Basic chunking | Recursive text splitter |

### Phase 2: Core Processing (Week 3-4)

| Task | Description | Deliverable |
|------|-------------|-------------|
| 2.1 | LlamaParse integration | Primary parser |
| 2.2 | LlamaIndex chunker | Header-based + semantic |
| 2.3 | Bedrock embedder | Titan v2 integration |
| 2.4 | MongoDB vector store | Initial storage |
| 2.5 | Router Lambda | Gate validation |
| 2.6 | Worker Lambda | Processing pipeline |

### Phase 3: S3 Vectors Migration (Week 5-6)

| Task | Description | Deliverable |
|------|-------------|-------------|
| 3.1 | S3 Vectors adapter | Custom LlamaIndex adapter |
| 3.2 | Dual-write mode | Write to both stores |
| 3.3 | Validation | Compare results |
| 3.4 | Cutover | S3 Vectors primary |

### Phase 4: Production Hardening (Week 7-8)

| Task | Description | Deliverable |
|------|-------------|-------------|
| 4.1 | Error handling | DLQ, retries, alerts |
| 4.2 | Observability | CloudWatch, Langfuse |
| 4.3 | Performance tuning | Batch sizes, concurrency |
| 4.4 | Documentation | Runbook, API docs |

---

## 11. Risks & Mitigations

### Technical Risks

| Risk | Probability | Impact | Mitigation |
|------|-------------|--------|------------|
| LlamaParse API downtime | Medium | High | PyMuPDF fallback |
| S3 Vectors not GA in time | Medium | Medium | Start with MongoDB, migrate later |
| Large doc processing timeout | Medium | Medium | Step Functions for 15+ min jobs |
| Bedrock throttling | Low | Medium | Exponential backoff, request limits |
| LlamaIndex breaking changes | Low | Medium | Pin versions, wrap in Protocols |

### Business Risks

| Risk | Probability | Impact | Mitigation |
|------|-------------|--------|------------|
| LlamaParse cost overrun | Medium | Medium | PyMuPDF for simple docs, monitor usage |
| Quality issues with parsing | Low | High | A/B test parsers, user feedback |
| Scale beyond projections | Low | Low | Architecture handles 10x scale |

### Operational Risks

| Risk | Probability | Impact | Mitigation |
|------|-------------|--------|------------|
| DLQ buildup | Medium | Medium | CloudWatch alarms, runbook |
| MongoDB connection exhaustion | Low | High | Connection pooling, limits |
| S3 Vectors migration issues | Medium | Medium | Dual-write, gradual cutover |

---

## Summary of Decisions

| Decision | Choice | Rationale |
|----------|--------|-----------|
| **Framework** | Hybrid (LlamaIndex + Custom) | Pluggability + OmInsights patterns |
| **Parser** | LlamaParse + PyMuPDF fallback | Best quality for legal/financial |
| **Vector Store** | S3 Vectors + MongoDB metadata | 90% cost savings, AWS native |
| **Architecture** | Router + Worker Lambdas | Error isolation, independent scaling |
| **Embeddings** | Bedrock Titan v2 (1024-dim) | AWS native, cost effective |

---

## Next Steps

1. **Review this document** - Founders/Tech Lead approval
2. **Finalize S3 Vectors timeline** - Check GA status
3. **Set up LlamaParse account** - Get API key, test limits
4. **Begin Phase 1** - Foundation work

---

*Document Status: AWAITING APPROVAL*
*Last Updated: March 2026*
