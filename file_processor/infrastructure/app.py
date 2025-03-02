#!/usr/bin/env python3
import os
import sys

from aws_cdk import App, Environment

# Add the parent directory to the path to import the base infrastructure stack
parent_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.append(parent_dir)

# Import the stacks
from file_processing_stack import FileProcessingStack
from base_infrastructure_stack import BaseInfrastructureStack

app = App()

# ✅ Define AWS Environment
aws_account = app.node.try_get_context('aws_account') or os.environ.get("CDK_DEFAULT_ACCOUNT")
aws_region = app.node.try_get_context('aws_region') or os.environ.get("CDK_DEFAULT_REGION", "us-east-1")

if not aws_account or not aws_region:
    raise ValueError("AWS account and region must be provided either via CDK context or environment variables.")

env = Environment(account=aws_account, region=aws_region)

# ✅ Define Deployment Environment
env_name = app.node.try_get_context("environment") or "dev"

print(f"🚀 Deploying Omni Insights in {aws_region} (Environment: {env_name})")

# **STEP 1: Deploy Base Infrastructure Stack**
base_stack = BaseInfrastructureStack(app, "OmInsightsBaseInfraStack", env=env)

# ✅ Ensure all SQS queues are passed correctly (for different regions & subscriptions)
sqs_queues = base_stack.sqs_queues  # Dictionary of SQS queues

# **STEP 2: Deploy File Processing Stack (Passing Required Dependencies)**
file_processing_stack = FileProcessingStack(
    app,
    "OmInsightsFileProcessingStack",
    vpc=base_stack.vpc,
    lambda_role=base_stack.lambda_role,
    sqs_queues=sqs_queues,  # ✅ Pass all SQS queues
    file_bucket=base_stack.file_bucket,  # ✅ Pass S3 Bucket from Base Stack
    env=env
)

print("✅ CDK App Initialization Complete. Running 'cdk synth'...")

app.synth()