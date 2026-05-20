# ========================================
# 🚀 OmInsights: Makefile (CI/CD + Infra)
# ========================================

.DEFAULT_GOAL := help

.PHONY: help setup-codeartifact install install-local-shared install-skopeo package-lambdas run test verify clean lint format all \
        docker-start docker-login ensure-docker docker-build docker-push \
        verify-ecr-image verify-deployment rollback-deployment \
        deploy-infra deploy-file-processing cdk-synth cdk-diff cdk-destroy infra-all \
        logs monitor print-vars print-ecr-image-uri run-opensearch-dashboard run-opensearch-local

# Python & Package Management
PYTHON ?= $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)
PIP ?= $(PYTHON) -m pip
PYTEST ?= $(PYTHON) -m pytest
UVICORN ?= $(if $(wildcard .venv/bin/uvicorn),.venv/bin/uvicorn,$(PYTHON) -m uvicorn)
CDK_APP_PYTHON ?= $(if $(wildcard .venv/bin/python),../.venv/bin/python,python3)
PORT ?= 8002

# Project Metadata
PROJECT_NAME := om-insights
VERSION := 0.1.0
ENV ?= dev
ENVIRONMENTS := dev staging prod

# AWS & Docker Settings
AWS_PROFILE ?=
AWS := aws $(if $(AWS_PROFILE),--profile $(AWS_PROFILE),)
# AWS Account & Region
AWS_ACCOUNT_ID ?= $(shell $(AWS) sts get-caller-identity --query Account --output text 2>/dev/null)
AWS_REGION ?= ap-south-1
CODEARTIFACT_DOMAIN ?= ominsights
CODEARTIFACT_REPOSITORY ?= ominsights-python
CODEARTIFACT_DOMAIN_OWNER ?= 119623945317
LOAD_ENV := if [ -f .env ]; then set -a; source .env; set +a; fi
# Docker & CDK
DOCKER := $(shell which docker 2>/dev/null || echo "docker")
CDK := cdk

# Function & ECR Naming
# Generate a hash of `requirements.txt` to track changes
DOCKERFILE_HASH = $(shell (command -v sha256sum >/dev/null 2>&1 && sha256sum Dockerfile || shasum -a 256 Dockerfile) | awk '{print $$1}' | cut -c1-8)
REQS_HASH = $(shell (command -v sha256sum >/dev/null 2>&1 && sha256sum requirements-runtime.txt || shasum -a 256 requirements-runtime.txt) | awk '{print $$1}' | cut -c1-8)
LAMBDA_FUNCTION_NAME := $(shell echo $(notdir $(CURDIR)) | tr '[:upper:]' '[:lower:]')
ECR_REPO_NAME := $(PROJECT_NAME)-$(LAMBDA_FUNCTION_NAME)
LAMBDA_IMAGE_NAME := $(LAMBDA_FUNCTION_NAME)
IMAGE_TAG = $(ENV)-latest-$(DOCKERFILE_HASH)-$(REQS_HASH)
NAT_GATEWAY_ENABLED ?= false
WORKSPACE_ROOT ?= $(abspath ..)
DOCKERFILE_PATH ?= om-insights-file-processing/Dockerfile
OMINSIGHTS_SHARED_VERSION ?= 0.6.4
DOCKER_BUILD_SECRET_ARGS = $(if $(PIP_INDEX_URL_SECRET_FILE),--secret id=pip_index_url,src=$(PIP_INDEX_URL_SECRET_FILE),)
# AWS CDK Context Parameters
CDK_CONTEXT = --context project_name=$(PROJECT_NAME) \
               --context environment=$(ENV) \
               --context ecr_repo_name=$(ECR_REPO_NAME) \
               --context lambda_image_name=$(LAMBDA_IMAGE_NAME) \
               --context image_tag=$(IMAGE_TAG) \
               --context aws_account=$(AWS_ACCOUNT_ID) \
               --context aws_region=$(AWS_REGION)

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

package-lambdas: ## Build Lambda zip artifacts
	./scripts/package_lambdas.sh

install-skopeo:
	@echo "Installing skopeo..."
	@if ! command -v skopeo >/dev/null 2>&1; then \
		if [[ "$$(uname)" == "Darwin" ]]; then \
			brew install skopeo; \
		elif [[ -f /etc/debian_version ]]; then \
			sudo apt update && sudo apt install -y skopeo; \
		elif [[ -f /etc/redhat-release ]]; then \
			sudo yum install -y skopeo; \
		else \
			echo "❌ Unsupported OS. Please install skopeo manually."; \
			exit 1; \
		fi \
	else \
		echo "✅ Skopeo is already installed."; \
	fi

# ===============================
# 🐳 Docker Utilities
# ===============================

docker-start:
	@echo "Starting Docker..."
	@if [ "$$(uname)" = "Darwin" ]; then open -a Docker && sleep 10; fi

docker-login:
	@echo "Logging into Docker..."
	$(DOCKER) login

ensure-docker: docker-start docker-login install-skopeo
	@echo "Docker & Skopeo are ready."

docker-build: ensure-docker
	@echo "Building Docker image..."
	$(DOCKER) build --platform linux/amd64 \
		-f $(WORKSPACE_ROOT)/$(DOCKERFILE_PATH) \
		--build-arg OMINSIGHTS_SHARED_VERSION=$(OMINSIGHTS_SHARED_VERSION) \
		$(DOCKER_BUILD_SECRET_ARGS) \
		-t $(LAMBDA_IMAGE_NAME):$(IMAGE_TAG) \
		$(WORKSPACE_ROOT)

create-ecr-repo:
	@echo "Checking if ECR repository exists..."
	@if ! $(AWS) ecr describe-repositories --repository-names $(ECR_REPO_NAME) --region $(AWS_REGION) > /dev/null 2>&1; then \
		echo "Creating ECR repository: $(ECR_REPO_NAME)"; \
		$(AWS) ecr create-repository --repository-name $(ECR_REPO_NAME) --region $(AWS_REGION); \
	fi

ECR_TOKEN = $(shell $(AWS) ecr get-login-password --region $(AWS_REGION))

docker-push: create-ecr-repo docker-build
	@echo "🔄 Logging into AWS ECR using profile $(AWS_PROFILE)..."
	$(AWS) ecr get-login-password --region $(AWS_REGION) | $(DOCKER) login --username AWS --password-stdin $(AWS_ACCOUNT_ID).dkr.ecr.$(AWS_REGION).amazonaws.com
	@echo "🔄 Tagging and pushing Docker image to ECR..."
	$(DOCKER) tag $(LAMBDA_IMAGE_NAME):$(IMAGE_TAG) $(AWS_ACCOUNT_ID).dkr.ecr.$(AWS_REGION).amazonaws.com/$(ECR_REPO_NAME):$(IMAGE_TAG)
	$(DOCKER) push $(AWS_ACCOUNT_ID).dkr.ecr.$(AWS_REGION).amazonaws.com/$(ECR_REPO_NAME):$(IMAGE_TAG)
	@echo "🔄 Re-authenticating before `skopeo copy`..."
	$(AWS) ecr get-login-password --region $(AWS_REGION) | $(DOCKER) login --username AWS --password-stdin $(AWS_ACCOUNT_ID).dkr.ecr.$(AWS_REGION).amazonaws.com
	@echo "🔄 Converting OCI image format to Docker v2 Schema 2 for AWS Lambda compatibility..."
	skopeo copy --override-arch=amd64 --override-os=linux --format v2s2 \
		--src-creds AWS:$(ECR_TOKEN) \
		--dest-creds AWS:$(ECR_TOKEN) \
		docker://$(AWS_ACCOUNT_ID).dkr.ecr.$(AWS_REGION).amazonaws.com/$(ECR_REPO_NAME):$(IMAGE_TAG) \
		docker://$(AWS_ACCOUNT_ID).dkr.ecr.$(AWS_REGION).amazonaws.com/$(ECR_REPO_NAME):$(IMAGE_TAG)

	@echo "✅ Image successfully converted to Docker v2 Schema 2 format."
	@echo "🗑️ Cleaning up old images in ECR, preserving any with '$(ENV)-latest-'..."
	@$(AWS) ecr list-images --repository-name $(ECR_REPO_NAME) --region $(AWS_REGION) --query 'imageIds[*]' --output json \
		| jq -c '.[]' \
		| grep -v '$(ENV)-latest-' \
		| jq -s '.' > delete_images.json

	@if [ -s delete_images.json ]; then \
		$(AWS) ecr batch-delete-image --repository-name $(ECR_REPO_NAME) --region $(AWS_REGION) --image-ids file://delete_images.json; \
		rm delete_images.json; \
		echo "✅ Old images deleted (those not matching $(ENV)-latest-)."; \
	else \
		echo "✅ No images found outside the pattern $(ENV)-latest-, so nothing to delete."; \
	fi

verify-ecr-image:
	@echo "🔍 Verifying image format in ECR..."
	skopeo inspect --raw docker://$(AWS_ACCOUNT_ID).dkr.ecr.$(AWS_REGION).amazonaws.com/$(ECR_REPO_NAME):$(IMAGE_TAG) | jq .

# ===============================
# 🚀 Deployment & CI/CD
# ===============================

deploy-infra:
	@echo "Deploying active File Processing CDK stack from infra/..."
	$(MAKE) deploy-file-processing

deploy-file-processing: check-aws
	@echo "Deploying File Processing Lambda..."
	cd infra && $(CDK) deploy --app "$(CDK_APP_PYTHON) app.py" --require-approval never \
	    OmInsightsFileProcessingStack
	@echo "✅ File Processing Deployment Complete!"

cdk-synth:
	@echo "Synthesizing active File Processing CDK stack..."
	cd infra && $(CDK) synth --app "$(CDK_APP_PYTHON) app.py" OmInsightsFileProcessingStack

cdk-diff:
	@echo "Diffing active File Processing CDK stack..."
	cd infra && $(CDK) diff --app "$(CDK_APP_PYTHON) app.py" OmInsightsFileProcessingStack

cdk-destroy:
	@echo "Destroying active File Processing CDK stack..."
	cd infra && $(CDK) destroy --app "$(CDK_APP_PYTHON) app.py" OmInsightsFileProcessingStack

verify-deployment:
	@echo "Verifying deployment status..."
	$(AWS) lambda get-function-configuration --function-name $(PROJECT_NAME)-file-processing-$(ENV)

rollback-deployment:
	@echo "Rolling back to previous File Processing Lambda version..."
	$(AWS) lambda update-function-code \
	  --function-name $(PROJECT_NAME)-file-processing-$(ENV) \
	  --image-uri $(AWS_ACCOUNT_ID).dkr.ecr.$(AWS_REGION).amazonaws.com/$(ECR_REPO_NAME):previous
	@echo "✅ Rolled back successfully!"

# ===============================
# 📊 Monitoring & Logging
# ===============================

logs:
	@echo "Fetching latest AWS Lambda logs..."
	$(AWS) logs tail /aws/lambda/$(PROJECT_NAME)-file-processing-$(ENV) --follow

monitor:
	@echo "Monitoring File Processing Lambda function..."
	$(AWS) lambda get-function --function-name $(PROJECT_NAME)-file-processing-$(ENV)

# ===============================
# 🔍 Debugging & Info Commands
# ===============================

print-vars:
	@echo "LAMBDA_FUNCTION_NAME: $(LAMBDA_FUNCTION_NAME)"
	@echo "ECR_REPO_NAME: $(ECR_REPO_NAME)"
	@echo "LAMBDA_IMAGE_NAME: $(LAMBDA_IMAGE_NAME)"
	@echo "IMAGE_TAG: $(IMAGE_TAG)"

print-ecr-image-uri:
	@echo "Full ECR Image URI: $(AWS_ACCOUNT_ID).dkr.ecr.$(AWS_REGION).amazonaws.com/$(ECR_REPO_NAME):$(IMAGE_TAG)"

run-opensearch-dashboard:
	@echo "Starting SSH tunnel for OpenSearch Dashboards on localhost:5601..."
	ssh -i ~/Downloads/omec2.pem -N -L 5601:vpc-ominights-uh4xluwsmhjtpcziv7uwt472fa.us-east-1.es.amazonaws.com:443 ec2-user@54.198.176.61

run-opensearch-local:
	@echo "Starting SSH tunnel for OpenSearch API on localhost:9201..."
	ssh -i ~/Downloads/omec2.pem -N -L 9201:vpc-ominights-uh4xluwsmhjtpcziv7uwt472fa.us-east-1.es.amazonaws.com:443 ec2-user@54.198.176.61
