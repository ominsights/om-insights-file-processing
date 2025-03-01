#!/usr/bin/env python3
import os
from aws_cdk import App, Environment
from base_infrastructure_stack import BaseInfrastructureStack

app = App()

# Define your AWS environment
env = Environment(
    account=os.environ.get("CDK_DEFAULT_ACCOUNT", ""),
    region=os.environ.get("CDK_DEFAULT_REGION", "us-east-1")
)

# Create the base infrastructure stack
base_infra = BaseInfrastructureStack(app, "OmniInsightsBaseInfraStack", env=env)

app.synth()