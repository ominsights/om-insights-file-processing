#!/usr/bin/env python3
import os
import sys
from aws_cdk import App, Environment
from lambda_stack import LambdaTestStack

# Add the parent directory to the path to import the base infrastructure stack
parent_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.append(parent_dir)

# Now import the base infrastructure stack
from infrastructure.base_infrastructure_stack import BaseInfrastructureStack

app = App()

# Define AWS environment
env = Environment(
    account=app.node.try_get_context('aws_account') or os.environ.get("CDK_DEFAULT_ACCOUNT", ""),
    region=app.node.try_get_context('aws_region') or os.environ.get("CDK_DEFAULT_REGION", "us-east-1")
)

# **STEP 1: Deploy Base Infrastructure Stack**
base_stack = BaseInfrastructureStack(app, "OmniInsightsBaseInfraStack", env=env)

# **STEP 2: Reference VPC and Lambda Role from Base Stack**
vpc = base_stack.vpc  # Directly use the VPC created in BaseInfrastructureStack
lambda_role = base_stack.lambda_role  # Directly use the Lambda Role

# **STEP 3: Deploy Lambda Stack**
lambda_stack = LambdaTestStack(
    app, 
    "OmniInsightsLambdaTestStack",
    vpc=vpc,
    lambda_role=lambda_role,
    env=env
)

app.synth()