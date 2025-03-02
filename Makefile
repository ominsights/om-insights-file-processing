.PHONY: install run test clean lint format all \
    docker-build docker-push deploy-lambda-update \
    cdk-synth cdk-deploy-infra cdk-deploy-processing \
    cdk-diff cdk-destroy-infra cdk-destroy-processing \
    verify-ecr-image create-ecr-repo \
    ensure-docker docker-start docker-login

### 🛠 Project Settings ###
PYTHON := /usr/bin/python3
PIP := /usr/bin/pip3
AWS := aws
CDK := cdk

PROJECT_NAME := om-insights
VERSION := 0.1.0
ENV ?= dev  # Default to "dev" unless overridden

### 🔄 Auto-detect AWS Account and Region ###
AWS_ACCOUNT_ID := $(shell $(AWS) sts get-caller-identity --query Account --output text)
AWS_REGION ?= $(shell $(AWS) configure get region || echo "us-east-1")

### 🚀 Docker and AWS Lambda Settings ###
DOCKER := $(shell which docker 2>/dev/null || echo "docker")
LAMBDA_FUNCTION_NAME := $(PROJECT_NAME)-file-processing-$(ENV)
ECR_REPO_NAME := $(PROJECT_NAME)-$(LAMBDA_FUNCTION_NAME)
LAMBDA_IMAGE_NAME := $(LAMBDA_FUNCTION_NAME)
IMAGE_TAG := $(ENV)-v$(VERSION)-$(shell git rev-parse --short HEAD)

### 🚀 CDK Context Parameters ###
CDK_CONTEXT := --context project_name=$(PROJECT_NAME) \
	           --context environment=$(ENV) \
	           --context ecr_repo_name=$(ECR_REPO_NAME) \
	           --context lambda_image_name=$(LAMBDA_IMAGE_NAME) \
	           --context image_tag=$(IMAGE_TAG) \
	           --context aws_account=$(AWS_ACCOUNT_ID) \
	           --context aws_region=$(AWS_REGION)

#######################
### 🔧 Setup Tools ###
#######################

install:
	@echo "📦 Installing dependencies..."
	$(PIP) install -r requirements.txt

# 🐳 Ensure Docker is Running
ensure-docker: docker-start docker-login
	@echo "✅ Docker is ready."

# 🖥️ Start Docker (MacOS)
docker-start:
	@echo "🛠 Starting Docker..."
	@if [ "$$(uname)" = "Darwin" ]; then \
	    open -a Docker && sleep 10; \
	    echo "✅ Docker started."; \
	else \
	    echo "⚠️  Start Docker manually on this OS."; \
	fi

# 🔑 Login to Docker
docker-login:
	@echo "🔐 Logging into Docker..."
	$(DOCKER) login

# 🧹 Cleanup temporary files
clean:
	find . -type f -name '*.pyc' -delete
	find . -type d -name '__pycache__' -delete

# 🔍 Lint and Format Code
lint:
	flake8 src

format:
	black src

all: install lint format test run

############################
### 📦 Docker Operations ###
############################

# 🏗️ Build Docker Image
docker-build: ensure-docker
	@echo "🔨 Building Docker image..."
	$(DOCKER) build --platform linux/amd64 -t $(LAMBDA_IMAGE_NAME):$(IMAGE_TAG) .

# 🗄️ Create ECR Repository (If Not Exists)
create-ecr-repo:
	@echo "🔍 Checking if ECR repository exists..."
	@if ! $(AWS) ecr describe-repositories --repository-names $(ECR_REPO_NAME) --region $(AWS_REGION) > /dev/null 2>&1; then \
		echo "🚀 Creating ECR repository: $(ECR_REPO_NAME)"; \
		$(AWS) ecr create-repository --repository-name $(ECR_REPO_NAME) --region $(AWS_REGION); \
	else \
		echo "✅ ECR repository already exists: $(ECR_REPO_NAME)"; \
	fi

# 🚀 Push Docker Image to ECR
docker-push: create-ecr-repo docker-build
	@echo "🚀 Pushing Docker image to AWS ECR..."
	$(AWS) ecr get-login-password --region $(AWS_REGION) | $(DOCKER) login --username AWS --password-stdin $(AWS_ACCOUNT_ID).dkr.ecr.$(AWS_REGION).amazonaws.com
	$(DOCKER) tag $(LAMBDA_IMAGE_NAME):$(IMAGE_TAG) $(AWS_ACCOUNT_ID).dkr.ecr.$(AWS_REGION).amazonaws.com/$(ECR_REPO_NAME):$(IMAGE_TAG)
	$(DOCKER) push $(AWS_ACCOUNT_ID).dkr.ecr.$(AWS_REGION).amazonaws.com/$(ECR_REPO_NAME):$(IMAGE_TAG)

# 🧐 Verify if Image Exists in ECR
verify-ecr-image:
	@echo "🔍 Checking if Docker image exists in ECR..."
	@if $(AWS) ecr describe-images --repository-name $(ECR_REPO_NAME) --image-ids imageTag=$(IMAGE_TAG) --region $(AWS_REGION) > /dev/null 2>&1; then \
	    echo "✅ Image exists in ECR"; \
	else \
	    echo "❌ Image NOT found in ECR"; \
	    exit 1; \
	fi

##########################
### 🚀 Lambda Updates ###
##########################

# 🚀 Update Lambda Code Without Full Deployment
deploy-lambda-update: docker-push
	@echo "🚀 Updating Lambda function with new Docker image..."
	@make verify-ecr-image
	$(AWS) lambda update-function-code \
	  --function-name $(LAMBDA_FUNCTION_NAME) \
	  --image-uri $(AWS_ACCOUNT_ID).dkr.ecr.$(AWS_REGION).amazonaws.com/$(ECR_REPO_NAME):$(IMAGE_TAG)
	@echo "✅ Lambda function updated successfully!"

#####################
### 🏗️ CDK Deploy ###
#####################

# 🏗️ CDK Synth (Generate CloudFormation Template)
cdk-synth:
	cd infrastructure && $(CDK) synth --app "python app.py" $(CDK_CONTEXT) --output cdk.out-$(IMAGE_TAG)

# 🚀 Deploy Base Infrastructure Stack
cdk-deploy-infra:
	@echo "🚀 Deploying Base Infrastructure Stack..."
	cd infrastructure && $(CDK) deploy --app "python app.py" $(CDK_CONTEXT) --require-approval never OmInsightsBaseInfraStack
	@echo "✅ Base Infrastructure Deployment Completed!"

# 🚀 Deploy File Processing Stack (Lambda, S3, SQS)
cdk-deploy-processing:
	@echo "🚀 Deploying File Processing Stack..."
	cd infrastructure && $(CDK) deploy --app "python app.py" $(CDK_CONTEXT) --require-approval never OmInsightsFileProcessingStack
	@echo "✅ File Processing Deployment Completed!"

# 🧐 Show Differences Between Deployed and Local Stack
cdk-diff:
	cd infrastructure && $(CDK) diff --app "python app.py" $(CDK_CONTEXT)

# ❌ Destroy Base Infrastructure Stack
cdk-destroy-infra:
	@echo "⚠️  Destroying Base Infrastructure Stack..."
	cd infrastructure && $(CDK) destroy --app "python app.py" $(CDK_CONTEXT) OmInsightsBaseInfraStack
	@echo "✅ Base Infrastructure Destroyed!"

# ❌ Destroy File Processing Stack
cdk-destroy-processing:
	@echo "⚠️  Destroying File Processing Stack..."
	cd infrastructure && $(CDK) destroy --app "python app.py" $(CDK_CONTEXT) OmInsightsFileProcessingStack
	@echo "✅ File Processing Stack Destroyed!"

#######################
### 🚀 Full Flows  ###
#######################

# 🔄 Full Infrastructure Deployment
deploy-infra-all: cdk-synth cdk-deploy-infra cdk-deploy-processing

# 🔄 Full Infrastructure Destroy
destroy-infra-all: cdk-destroy-infra cdk-destroy-processing

# 📜 Print Environment Variables for Debugging
print-vars:
	@echo "🔎 Debugging Variables:"
	@echo "LAMBDA_FUNCTION_NAME: $(LAMBDA_FUNCTION_NAME)"
	@echo "ECR_REPO_NAME: $(ECR_REPO_NAME)"
	@echo "LAMBDA_IMAGE_NAME: $(LAMBDA_IMAGE_NAME)"
	@echo "IMAGE_TAG: $(IMAGE_TAG)"
	@echo "AWS_REGION: $(AWS_REGION)"
	@echo "AWS_ACCOUNT_ID: $(AWS_ACCOUNT_ID)"