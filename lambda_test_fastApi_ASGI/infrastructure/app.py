#!/usr/bin/env python3
import os
import sys
from aws_cdk import App, Environment
from lambda_stack import FastApiLambdaStack

# Add the infrastructure directory to the path to import the base infrastructure stack
sys.path.append(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "infrastructure"))
from base_infrastructure_stack import BaseInfrastructureStack

app = App()

# Define your AWS environment
env = Environment(
    account=os.environ.get("CDK_DEFAULT_ACCOUNT", ""),
    region=os.environ.get("CDK_DEFAULT_REGION", "us-east-1")
)

# Import the base infrastructure stack
base_infra_stack_name = "OmniInsightsBaseInfraStack"
base_infra = BaseInfrastructureStack.from_lookup(app, "ImportedBaseInfra", stack_name=base_infra_stack_name)

# Create the Lambda stack
lambda_stack = FastApiLambdaStack(app, "OmniInsightsFastApiLambdaStack", 
                                 vpc=base_infra.vpc,
                                 lambda_role=base_infra.lambda_role,
                                 env=env)

app.synth()