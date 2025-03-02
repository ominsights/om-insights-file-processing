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

env = Environment(
    account=os.environ.get("CDK_DEFAULT_ACCOUNT"),
    region=os.environ.get("CDK_DEFAULT_REGION", "us-east-1")
)

# **Deploy Base Stack First**
base_stack = BaseInfrastructureStack(app, "OmInsightsBaseInfraStack", env=env)

# **Deploy File Processing Stack After Base Stack is Ready**
file_processing_stack = FileProcessingStack(
    app,
    "OmInsightsFileProcessingStack",
    vpc=base_stack.vpc,
    lambda_role=base_stack.lambda_role,
    sqs_queues=base_stack.sqs_queues,
    file_bucket=base_stack.file_bucket,
    file_metadata_table=base_stack.file_metadata_table,
    env=env
)

app.synth()