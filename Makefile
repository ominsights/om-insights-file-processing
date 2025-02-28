.PHONY: install run test clean lint format all cdk-synth cdk-deploy cdk-diff cdk-destroy infra

PYTHON := /usr/bin/python3
PIP := /usr/bin/pip3
# AWS and Docker settings
AWS_ACCOUNT_ID := $(shell aws sts get-caller-identity --query Account --output text)
AWS_REGION := us-east-1
DOCKER := docker
AWS := aws
CDK := cdk

# Get the Lambda function name from the directory name and convert to lowercase
LAMBDA_FUNCTION_NAME := $(shell echo $(notdir $(CURDIR)) | tr '[:upper:]' '[:lower:]')

# UUID file and generation
UUID_FILE := .ecr_uuid
UUID := $(shell [ -f $(UUID_FILE) ] && cat $(UUID_FILE) || (uuidgen | tr '[:upper:]' '[:lower:]' | tee $(UUID_FILE)))

# Generate ECR repository name
ECR_REPO_NAME := $(LAMBDA_FUNCTION_NAME)-$(UUID)

# Set Lambda image name to be the same as the function name
LAMBDA_IMAGE_NAME := $(LAMBDA_FUNCTION_NAME)

# Image tag (using git commit hash)
IMAGE_TAG := $(shell git rev-parse --short HEAD)

install:
	$(PIP) install -r requirements.txt
	@if ! command -v skopeo >/dev/null 2>&1; then \
		echo "Installing skopeo..."; \
		if [[ "$$(uname)" == "Darwin" ]]; then \
			brew install skopeo; \
		elif [[ -f /etc/debian_version ]]; then \
			sudo apt update && sudo apt install -y skopeo; \
		elif [[ -f /etc/redhat-release ]]; then \
			sudo yum install -y skopeo; \
		else \
			echo "Unsupported OS. Please install skopeo manually."; \
			exit 1; \
		fi \
	else \
		echo "Skopeo is already installed."; \
	fi

run:
	$(PYTHON) src/main.py

test:
	pytest

clean:
	find . -type f -name '*.pyc' -delete
	find . -type d -name '__pycache__' -delete

lint:
	flake8 src

format:
	black src

all: install lint format test run
# Docker build and push
docker-build:
	$(DOCKER) build --platform linux/amd64 -t $(LAMBDA_IMAGE_NAME):$(IMAGE_TAG) .
# Add this new command to create the ECR repository if it doesn't exist
create-ecr-repo:
	@if ! $(AWS) ecr describe-repositories --repository-names $(ECR_REPO_NAME) --region $(AWS_REGION) > /dev/null 2>&1; then \
		echo "Creating ECR repository: $(ECR_REPO_NAME)"; \
		$(AWS) ecr create-repository --repository-name $(ECR_REPO_NAME) --region $(AWS_REGION); \
	else \
		echo "ECR repository already exists: $(ECR_REPO_NAME)"; \
	fi

# Update the docker-push target to depend on create-ecr-repo
docker-push: create-ecr-repo docker-build
	$(AWS) ecr get-login-password --region $(AWS_REGION) | $(DOCKER) login --username AWS --password-stdin $(AWS_ACCOUNT_ID).dkr.ecr.$(AWS_REGION).amazonaws.com
	# Tag and push the image to ECR
	$(DOCKER) tag $(LAMBDA_IMAGE_NAME):$(IMAGE_TAG) $(AWS_ACCOUNT_ID).dkr.ecr.$(AWS_REGION).amazonaws.com/$(ECR_REPO_NAME):$(IMAGE_TAG)
	$(DOCKER) push $(AWS_ACCOUNT_ID).dkr.ecr.$(AWS_REGION).amazonaws.com/$(ECR_REPO_NAME):$(IMAGE_TAG)

	# Authenticate skopeo with AWS ECR
	aws ecr get-login-password --region $(AWS_REGION) | skopeo login --username AWS --password-stdin $(AWS_ACCOUNT_ID).dkr.ecr.$(AWS_REGION).amazonaws.com

	# Ensure correct format and architecture
	skopeo copy --override-arch=amd64 --override-os=linux --format v2s2 \
		docker://$(AWS_ACCOUNT_ID).dkr.ecr.$(AWS_REGION).amazonaws.com/$(ECR_REPO_NAME):$(IMAGE_TAG) \
		docker://$(AWS_ACCOUNT_ID).dkr.ecr.$(AWS_REGION).amazonaws.com/$(ECR_REPO_NAME):$(IMAGE_TAG)
# Verify the image manifest format
	make verify-image-format

verify-image-format:
	@echo "Verifying image format in ECR..."
	skopeo inspect --raw docker://$(AWS_ACCOUNT_ID).dkr.ecr.$(AWS_REGION).amazonaws.com/$(ECR_REPO_NAME):$(IMAGE_TAG) | jq .

# Verify if the Docker image exists in ECR
verify-ecr-image:
	@echo "Verifying image in ECR: $(AWS_ACCOUNT_ID).dkr.ecr.$(AWS_REGION).amazonaws.com/$(ECR_REPO_NAME):$(IMAGE_TAG)"
	@if $(AWS) ecr describe-images --repository-name $(ECR_REPO_NAME) --image-ids imageTag=$(IMAGE_TAG) --region $(AWS_REGION) > /dev/null 2>&1; then \
        echo "✅ Image exists in ECR"; \
	else \
        echo "❌ Image does not exist in ECR"; \
        exit 1; \
	fi

# Infrastructure commands
# Synthesize the CloudFormation template
cdk-synth:
	cd infrastructure && $(CDK) synth --app "python app.py" \
		-c ecr_repo_name=$(ECR_REPO_NAME) \
		-c lambda_image_name=$(LAMBDA_IMAGE_NAME) \
		-c image_tag=$(IMAGE_TAG) \
		--output cdk.out-$(IMAGE_TAG)

# Deploy all stacks
cdk-deploy-all: docker-push
	cd infrastructure && $(CDK) deploy --app "python app.py" \
		-c ecr_repo_name=$(ECR_REPO_NAME) \
		-c lambda_image_name=$(LAMBDA_IMAGE_NAME) \
		-c image_tag=$(IMAGE_TAG) \
		--all

# Deploy only the network stack
cdk-deploy-network:
	cd infrastructure && $(CDK) deploy --app "python app.py" \
		-c ecr_repo_name=$(ECR_REPO_NAME) \
		-c lambda_image_name=$(LAMBDA_IMAGE_NAME) \
		-c image_tag=$(IMAGE_TAG) \
		NetworkStack

# Deploy only the backend stack
# Deploy only the backend stack
cdk-deploy-backend:
	@echo "========================================="
	@echo "🚀 Starting backend deployment..."
	@echo "========================================="
	@echo ""

	@echo "🔄 Building and pushing Docker image..."
	@make docker-build
	@make docker-push
	@echo "✅ Docker build and push completed."
	@echo ""

	@echo "🔍 Verifying image in ECR..."
	@make verify-ecr-image
	@echo ""

	@echo "📂 Changing to infrastructure directory..."
	cd infrastructure && \
		echo "🚀 Running CDK deploy for BackendStack..." && \
		$(CDK) deploy --app "python app.py" \
			-c ecr_repo_name=$(ECR_REPO_NAME) \
			-c lambda_image_name=$(LAMBDA_IMAGE_NAME) \
			-c image_tag=$(IMAGE_TAG) \
			--output cdk.out-$(IMAGE_TAG) \
			BackendStack --require-approval never

	@echo ""
	@echo "✅ Backend deployment completed successfully!"
	@echo "========================================="

# Show the difference between the deployed and local CDK stack
cdk-diff:
	cd infrastructure && $(CDK) diff --app "python app.py" \
		-c ecr_repo_name=$(ECR_REPO_NAME) \
		-c lambda_image_name=$(LAMBDA_IMAGE_NAME) \
		-c image_tag=$(IMAGE_TAG)

# Destroy all deployed stacks
cdk-destroy-all:
	cd infrastructure && $(CDK) destroy --app "python app.py" \
		-c ecr_repo_name=$(ECR_REPO_NAME) \
		-c lambda_image_name=$(LAMBDA_IMAGE_NAME) \
		-c image_tag=$(IMAGE_TAG) \
		--all

# Destroy only the network stack
cdk-destroy-network:
	cd infrastructure && $(CDK) destroy --app "python app.py" \
		-c ecr_repo_name=$(ECR_REPO_NAME) \
		-c lambda_image_name=$(LAMBDA_IMAGE_NAME) \
		-c image_tag=$(IMAGE_TAG) \
		NetworkStack

# Destroy only the backend stack
cdk-destroy-backend:
	cd infrastructure && $(CDK) destroy --app "python app.py" \
		-c ecr_repo_name=$(ECR_REPO_NAME) \
		-c lambda_image_name=$(LAMBDA_IMAGE_NAME) \
		-c image_tag=$(IMAGE_TAG) \
		BackendStack

# Shortcuts for full infrastructure operations
infra-all: cdk-synth cdk-deploy-all
infra-network: cdk-synth cdk-deploy-network
infra-backend: cdk-synth cdk-deploy-backend

# Print environment variables (for debugging)
print-vars:
	@echo "LAMBDA_FUNCTION_NAME: $(LAMBDA_FUNCTION_NAME)"
	@echo "ECR_REPO_NAME: $(ECR_REPO_NAME)"
	@echo "LAMBDA_IMAGE_NAME: $(LAMBDA_IMAGE_NAME)"
	@echo "IMAGE_TAG: $(IMAGE_TAG)"
	@echo "UUID: $(UUID)"

print-ecr-image-uri:
	@echo "Full ECR image URI: $(AWS_ACCOUNT_ID).dkr.ecr.$(AWS_REGION).amazonaws.com/$(ECR_REPO_NAME):$(IMAGE_TAG)"