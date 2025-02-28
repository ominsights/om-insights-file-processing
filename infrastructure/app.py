#!/usr/bin/env python3
import os
import aws_cdk as cdk
from network_stack import NetworkStack
from backend_stack import OmInsightsBackendStack

app = cdk.App()

# Create the network stack
network_stack = NetworkStack(app, "NetworkStack")

# Create the backend stack, passing the VPC from the network stack
backend_stack = OmInsightsBackendStack(app, "BackendStack", vpc=network_stack.vpc)

# Add dependencies
backend_stack.add_dependency(network_stack)

app.synth()