# sed -i '' 's/^    /\t/g' Makefile --> run this to format
.PHONY: install run test clean lint format all cdk-synth cdk-deploy cdk-diff cdk-destroy infra deploy-all deploy-lambda-test deploy-all-lambdas

PYTHON := /usr/bin/python3
PIP := /usr/bin/pip3

# Project settings
PROJECT_NAME := om-insights
VERSION := 0.1.0
ENV ?= dev

# Available environments
ENVIRONMENTS := dev staging prod

# AWS and Docker settings
AWS_ACCOUNT_ID := $(shell aws sts get-caller-identity --query Account --output text)
AWS_REGION ?= us-east-1
# Find Docker in PATH dynamically
DOCKER := $(shell which docker 2>/dev/null || echo "docker")
AWS := aws
CDK := cdk

# Get the Lambda function name from the directory name and convert to lowercase
#TODO: use the path of the geo_region_lambda you want to deploy
LAMBDA_FUNCTION_NAME := $(shell echo $(notdir $(CURDIR)) | tr '[:upper:]' '[:lower:]')

# ECR repository naming - following best practices
ECR_REPO_NAME := $(PROJECT_NAME)-$(LAMBDA_FUNCTION_NAME)

# Set Lambda image name to be the same as the function name
LAMBDA_IMAGE_NAME := $(LAMBDA_FUNCTION_NAME)

# Image tag with environment, version and git commit hash for traceability
IMAGE_TAG := $(ENV)-v$(VERSION)-$(shell git rev-parse --short HEAD)

# CDK context parameters
CDK_CONTEXT := --context project_name=$(PROJECT_NAME) \
	           --context environment=$(ENV) \
	           --context ecr_repo_name=$(ECR_REPO_NAME) \
	           --context lambda_image_name=$(LAMBDA_IMAGE_NAME) \
	           --context image_tag=$(IMAGE_TAG) \
	           --context aws_account=$(AWS_ACCOUNT_ID) \
	           --context aws_region=$(AWS_REGION)
# Start Docker application (macOS specific)
docker-start:
	@echo "Starting Docker application..."
	@if [ "$$(uname)" = "Darwin" ]; then \
	    open -a Docker; \
	    echo "Waiting for Docker to start..."; \
	    sleep 10; \
	    echo "Docker should be running now."; \
	else \
	    echo "This command is only supported on macOS. On other platforms, please start Docker manually."; \
	fi

# Login to Docker
docker-login:
	@echo "Logging in to Docker..."
	$(DOCKER) login

# Combined command to ensure Docker is running and logged in
ensure-docker: docker-start docker-login
	@echo "Docker is ready to use."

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
docker-build: ensure-docker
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
deploy-file-processing-infra:
	cd file_processor/infrastructure && $(CDK) deploy --app "python app.py" \
	    -c project_name=$(PROJECT_NAME) \
	    -c environment=$(ENV) \
	  	-c ecr_repo_name=$(ECR_REPO_NAME) \
	    -c lambda_image_name=$(LAMBDA_IMAGE_NAME) \
	    -c image_tag=$(IMAGE_TAG) \
	    -c aws_account_id=$(AWS_ACCOUNT_ID) \
	    -c aws_region=$(AWS_REGION) \
	    --require-approval never \
	    OmInsightsBaseInfraStack
	@echo ""
	@echo "✅ file-processing infra deployment completed successfully!"
	@echo "========================================="


deploy-file-processing: docker-push
	@echo "🔍 Verifying image in ECR..."
	@make verify-ecr-image
	@echo "========================================="
	@echo "🚀 Deploying File processing function..."
	@echo "========================================="
	@echo ""
	cd file_processor/infrastructure && $(CDK) deploy --app "python app.py" \
	    -c project_name=$(PROJECT_NAME) \
	    -c environment=$(ENV) \
	  	-c ecr_repo_name=$(ECR_REPO_NAME) \
	    -c lambda_image_name=$(LAMBDA_IMAGE_NAME) \
	    -c image_tag=$(IMAGE_TAG) \
	    -c aws_account_id=$(AWS_ACCOUNT_ID) \
	    -c aws_region=$(AWS_REGION) \
	    --require-approval never \
	    OmInsightsFileProcessingStack
	@echo ""
	@echo "✅ File processing deployment completed successfully!"
	@echo "========================================="

# Deploy updated Lambda code without full CDK redeployment
deploy-file-processing-update: docker-push
	@echo "========================================="
	@echo "🚀 Updating File Processing Lambda function with new Docker image..."
	@echo "========================================="
	@echo ""



	# Ensure image exists in ECR before updating Lambda
	@make verify-ecr-image

	# Update Lambda function to use the new image
	$(AWS) lambda update-function-code \
	  --function-name $(PROJECT_NAME)-file-processing-$(ENV) \
	  --image-uri $(AWS_ACCOUNT_ID).dkr.ecr.$(AWS_REGION).amazonaws.com/$(ECR_REPO_NAME):$(IMAGE_TAG)

	@echo ""
	@echo "✅ Lambda function updated successfully!"
	@echo "========================================="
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
cdk-deploy-backend:
	@echo "========================================="
	@echo "🚀 Starting backend deployment..."
	@echo "========================================="
	@echo ""

	@echo "🔄 Building and pushing Docker image..."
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
	        -c aws_account_id=$(AWS_ACCOUNT_ID) \
	        -c aws_region=$(AWS_REGION) \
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