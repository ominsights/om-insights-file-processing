# ========================================
# 🚀 OmInsights: Makefile (CI/CD + Infra)
# ========================================

.DEFAULT_GOAL := help

.PHONY: help setup-codeartifact install install-local-shared run test verify \
        docker-build \
        deploy-infra deploy-file-processing cdk-synth cdk-diff cdk-destroy \
        print-vars

# Python & Package Management
PYTHON ?= $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)
PIP ?= $(PYTHON) -m pip
PYTEST ?= $(PYTHON) -m pytest
UVICORN ?= $(if $(wildcard .venv/bin/uvicorn),.venv/bin/uvicorn,$(PYTHON) -m uvicorn)
CDK_APP_PYTHON ?= $(if $(wildcard .venv/bin/python),../.venv/bin/python,python3)
PORT ?= 8002

# Project Metadata
ENV ?= dev

# AWS & Docker Settings
AWS_PROFILE ?=
AWS := aws $(if $(AWS_PROFILE),--profile $(AWS_PROFILE),)
AWS_REGION ?= ap-south-1
CODEARTIFACT_DOMAIN ?= ominsights
CODEARTIFACT_REPOSITORY ?= ominsights-python
CODEARTIFACT_DOMAIN_OWNER ?= 119623945317
LOAD_ENV := if [ -f .env ]; then set -a; source .env; set +a; fi
# Docker & CDK
DOCKER := $(shell which docker 2>/dev/null || echo "docker")
CDK := cdk

# Local image naming
DOCKERFILE_HASH = $(shell (command -v sha256sum >/dev/null 2>&1 && sha256sum Dockerfile || shasum -a 256 Dockerfile) | awk '{print $$1}' | cut -c1-8)
REQS_HASH = $(shell (command -v sha256sum >/dev/null 2>&1 && sha256sum requirements-runtime.txt || shasum -a 256 requirements-runtime.txt) | awk '{print $$1}' | cut -c1-8)
LAMBDA_IMAGE_NAME := om-insights-file-processing
IMAGE_TAG = $(ENV)-latest-$(DOCKERFILE_HASH)-$(REQS_HASH)
DOCKER_CONTEXT ?= .
DOCKERFILE_PATH ?= Dockerfile
OMINSIGHTS_SHARED_VERSION ?= 0.6.7
DOCKER_BUILD_SECRET_ARGS = $(if $(PIP_INDEX_URL_SECRET_FILE),--secret id=pip_index_url,src=$(PIP_INDEX_URL_SECRET_FILE),)

# Ensure AWS credentials are set before proceeding
check-aws:
	@echo "🔍 Verifying AWS Credentials..."
	@if ! $(AWS) sts get-caller-identity > /dev/null 2>&1; then \
	  echo "❌ AWS Credentials not found. Please configure AWS CLI (aws configure)"; exit 1; \
	fi
	@echo "✅ AWS Credentials Verified!"

help: ## Show available commands
	@echo "file-processing available commands:"
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "  %-24s %s\n", $$1, $$2}'

# ===============================
# 🛠️ Install Dependencies
# ===============================

setup-codeartifact: ## Configure pip to install private packages from CodeArtifact
	aws codeartifact login --tool pip --domain $(CODEARTIFACT_DOMAIN) --domain-owner $(CODEARTIFACT_DOMAIN_OWNER) --repository $(CODEARTIFACT_REPOSITORY) --region $(AWS_REGION)

install: ## Install dependencies from pinned requirements
	$(PIP) install -r requirements.txt

install-local-shared: ## Override packaged shared layer with sibling editable checkout
	$(PIP) install -e ../ominsights-shared

run: ## Run the local FastAPI wrapper on port $(PORT)
	bash -lc '$(LOAD_ENV); $(UVICORN) app:app --host 0.0.0.0 --port $(PORT) --reload'

test: ## Run the File Processing test suite
	$(PYTEST) -q

verify: ## Verify core modules import without starting the worker app
	bash -lc '$(LOAD_ENV); $(PYTHON) -c "from file_processor.models.document import DocumentProcessingMessage; from file_processor.processing.pipeline import DocumentProcessor; print('\''file-processing import smoke passed'\'')"'

# ===============================
# 🐳 Docker Utilities
# ===============================

docker-build: ## Build the File Processing Lambda image locally
	@echo "Building Docker image..."
	$(DOCKER) build --platform linux/amd64 \
		-f $(DOCKERFILE_PATH) \
		--build-arg OMINSIGHTS_SHARED_VERSION=$(OMINSIGHTS_SHARED_VERSION) \
		$(DOCKER_BUILD_SECRET_ARGS) \
		-t $(LAMBDA_IMAGE_NAME):$(IMAGE_TAG) \
		$(DOCKER_CONTEXT)

# ===============================
# 🚀 Deployment & CI/CD
# ===============================

deploy-infra: ## Deploy the active File Processing CDK stack
	@echo "Deploying active File Processing CDK stack from infra/..."
	$(MAKE) deploy-file-processing

deploy-file-processing: check-aws ## Deploy Router, Worker, and Reindex Lambdas
	@echo "Deploying File Processing Lambda..."
	cd infra && $(CDK) deploy --app "$(CDK_APP_PYTHON) app.py" --require-approval never \
	    OmInsightsFileProcessingStack
	@echo "✅ File Processing Deployment Complete!"

cdk-synth: ## Synthesize the active File Processing CDK stack
	@echo "Synthesizing active File Processing CDK stack..."
	cd infra && $(CDK) synth --app "$(CDK_APP_PYTHON) app.py" OmInsightsFileProcessingStack

cdk-diff: ## Diff the active File Processing CDK stack
	@echo "Diffing active File Processing CDK stack..."
	cd infra && $(CDK) diff --app "$(CDK_APP_PYTHON) app.py" OmInsightsFileProcessingStack

cdk-destroy: ## Destroy the active File Processing CDK stack
	@echo "Destroying active File Processing CDK stack..."
	cd infra && $(CDK) destroy --app "$(CDK_APP_PYTHON) app.py" OmInsightsFileProcessingStack

# ===============================
# 🔍 Debugging & Info Commands
# ===============================

print-vars: ## Print local image naming variables
	@echo "LAMBDA_IMAGE_NAME: $(LAMBDA_IMAGE_NAME)"
	@echo "IMAGE_TAG: $(IMAGE_TAG)"
