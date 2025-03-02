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

# Define AWS environment
env = Environment(
    account=app.node.try_get_context('aws_account') or os.environ.get("CDK_DEFAULT_ACCOUNT", ""),
    region=app.node.try_get_context('aws_region') or os.environ.get("CDK_DEFAULT_REGION", "us-east-1")
)

# Define environment
env_name = app.node.try_get_context("environment") or "dev"

# **STEP 1: Deploy Base Infrastructure Stack**
base_stack = BaseInfrastructureStack(app, "OmInsightsBaseInfraStack", env=env)

# **STEP 2: Deploy File Processing Stack (Passing Required Dependencies)**
file_processing_stack = FileProcessingStack(
    app,
    "OmInsightsFileProcessingStack",
    vpc=base_stack.vpc,
    lambda_role=base_stack.lambda_role,
    sqs_queue=base_stack.sqs_queue,  # Pass SQS Queue from Base Stack
    file_bucket=base_stack.file_bucket,  # Pass S3 Bucket from Base Stack
    env=env
)

app.synth()