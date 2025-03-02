#!/usr/bin/env python3
import os
import sys

from aws_cdk import App, Environment, Tags
# Add the parent directory to the path to properly import the stacks
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from infrastructure.stacks.base_infrastructure_stack import BaseInfrastructureStack
from infrastructure.stacks.s3_stack import S3Stack
from stacks.sqs_stack import SqsStack

app = App()

# Define AWS environment
env = Environment(
    account=app.node.try_get_context('aws_account') or os.environ.get("CDK_DEFAULT_ACCOUNT", ""),
    region=app.node.try_get_context('aws_region') or os.environ.get("CDK_DEFAULT_REGION", "us-east-1")
)
# Define environment
env_name = app.node.try_get_context("env") or "dev"


# Create the base infrastructure stack like VPC and Lambda Role and add policy to allow S3 access etc
base_infra = BaseInfrastructureStack(app, "OmInsightsBaseInfraStack", env=env)
Tags.of(base_infra).add("Environment", env_name)

# Create the sqs stack for creating SQS queues for module usage
sqs_stack = SqsStack(app, f"OmInsightsSqsStack-{env_name}")
Tags.of(sqs_stack).add("Environment", env_name)

# Create the S3 stack for file uploads
s3_stack = S3Stack(app, f"OmInsightsS3Stack-{env_name}", env=env)
Tags.of(s3_stack).add("Environment", env_name)


app.synth()