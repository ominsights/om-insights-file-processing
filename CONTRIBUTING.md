# Contributing to om-insights-file-processing

File Processing is the async document worker. It downloads uploaded files, parses documents, chunks text, creates embeddings, writes retrieval chunks, writes extracted references, and updates document processing status.

## Prerequisites

Baseline OmInsights tools: Python 3.11, Node.js 20+ for current UI/CDK tooling, AWS CLI, and Docker. Install only the tools needed by this repo.

- Python 3.11
- AWS CLI authenticated to account `119623945317`
- Docker, for Lambda image and package checks
- MongoDB access for local document metadata/chunk writes

## Configure Pip

```bash
make setup-codeartifact
```

Equivalent raw command:

```bash
aws codeartifact login --tool pip --domain ominsights --domain-owner 119623945317 --repository ominsights-python --region ap-south-1
```

## Install

```bash
make install
```

## Configure Environment

```bash
cp .env.example .env
```

Fill local values only. Never commit real secrets.

## Run Locally

```bash
make run
```

Runs the local FastAPI worker wrapper at `http://localhost:8002`.

## Test

```bash
make test
```

## Verify

```bash
make verify
```

## Shared Layer

Normal installs use `ominsights-shared==0.6.2` from CodeArtifact. Do not clone another service repo to run FP.

When editing shared locally:

```bash
make install-local-shared
```

Shared repo: https://github.com/ominsights/ominsights-shared

Platform onboarding: https://github.com/ominsights/ominsights-docs/blob/main/ONBOARDING.md
