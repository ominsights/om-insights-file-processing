#!/usr/bin/env python3
"""
CDK App — File Processing Infrastructure.

Deploys:
  1. BaseInfrastructureStack — VPC, SQS input queue, EFS, IAM, S3
  2. RouterLambdaStack — Router Lambda + Worker SQS queue
  3. WorkerLambdaStack — Worker Lambda (processing pipeline)

Architecture:
  Business Service → Input SQS → Router Lambda → Worker SQS → Worker Lambda
"""
import os
import sys

from aws_cdk import App, Environment

# Add the parent directory to the path for base infrastructure import
parent_dir=os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.append(parent_dir)

from base_infrastructure_stack import BaseInfrastructureStack
from file_processor.infrastructure.router_lambda_stack import RouterLambdaStack
from file_processor.infrastructure.worker_lambda_stack import WorkerLambdaStack

app=App()

# ── AWS Environment ─────────────────────────────────────────────────────────
env=Environment(account=os.environ.get("CDK_DEFAULT_ACCOUNT"),
				region=os.environ.get("CDK_DEFAULT_REGION", "ap-south-1"), )

# ── Context values ──────────────────────────────────────────────────────────
image_tag=app.node.try_get_context("image_tag") or "latest"

# ── Step 1: Base Infrastructure (VPC, SQS, EFS, IAM, S3) ───────────────────
base_stack=BaseInfrastructureStack(app, "OmInsightsBaseInfraStack", env=env)

# ── Step 2: Router Lambda (gate validation + Worker SQS queue) ──────────────
router_stack=RouterLambdaStack(app, "OmInsightsRouterLambdaStack", vpc=base_stack.vpc,
							   lambda_role=base_stack.lambda_role, repository=base_stack.repository,
							   image_tag=image_tag, input_queue=base_stack.input_queue,
							   lambda_security_group=base_stack.lambda_security_group, env=env, )
router_stack.add_dependency(base_stack)

# ── Step 3: Worker Lambda (document processing pipeline) ────────────────────
worker_stack=WorkerLambdaStack(app, "OmInsightsWorkerLambdaStack", vpc=base_stack.vpc,
							   lambda_role=base_stack.lambda_role, repository=base_stack.repository,
							   image_tag=image_tag, worker_queue=router_stack.worker_queue,
							   lambda_security_group=base_stack.lambda_security_group,
							   efs_file_system=getattr(base_stack, "efs_file_system", None),
							   efs_access_point=getattr(base_stack, "efs_access_point", None), env=env, )
worker_stack.add_dependency(router_stack)

# ── Synthesize ──────────────────────────────────────────────────────────────
app.synth()