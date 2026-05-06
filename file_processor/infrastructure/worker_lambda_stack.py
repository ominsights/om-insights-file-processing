# file_processor/infrastructure/worker_lambda_stack.py
"""
Worker Lambda CDK Stack.

Creates the Worker Lambda for document processing:
- Heavy Lambda (1024 MB, 5 min timeout)
- Triggered by Worker SQS (from Router Lambda)
- Processes: download → parse → chunk → embed → store

Config-driven design:
- All settings from infra_config.yaml
- Naming: {project_name}-{component}-{environment}
- Vertical-agnostic (vertical config loaded at runtime from message)

Architecture:
┌─────────────────────────────────────────────────────────────────────────────┐
│  ┌─────────────┐                                                            │
│  │  Worker SQS │  ← Router Lambda sends validated messages here             │
│  └──────┬──────┘                                                            │
│         │                                                                    │
│         ▼                                                                    │
│  ┌─────────────────────────────────────┐                                    │
│  │         WORKER LAMBDA               │  ← This stack creates this         │
│  │  • Load vertical config from msg    │                                    │
│  │  • Download from S3                 │                                    │
│  │  • Parse (LlamaParse)               │                                    │
│  │  • Chunk (header-based)             │                                    │
│  │  • Embed (configured provider)      │                                    │
│  │  • Store (S3 Vectors + MongoDB)     │                                    │
│  └─────────────────────────────────────┘                                    │
└─────────────────────────────────────────────────────────────────────────────┘
"""
import os

import yaml
from aws_cdk import (Stack, Duration, Size, CfnOutput, aws_lambda as lambda_, aws_logs as logs, aws_iam as iam,
					 aws_ec2 as ec2, aws_sqs as sqs, aws_efs as efs, )
from aws_cdk.aws_lambda_event_sources import SqsEventSource
from constructs import Construct


class WorkerLambdaStack(Stack):
	"""
	CDK Stack for Worker Lambda.
	
	Creates:
	- Worker Lambda (document processing pipeline)
	
	All settings from infra_config.yaml - nothing hardcoded.
	"""
	
	def __init__(self, scope: Construct, construct_id: str, vpc: ec2.Vpc, lambda_role: iam.Role, repository,
				 image_tag: str, worker_queue: sqs.Queue, lambda_security_group: ec2.SecurityGroup,
				 efs_file_system: efs.FileSystem = None, efs_access_point: efs.AccessPoint = None, **kwargs, ) -> None:
		super().__init__(scope, construct_id, **kwargs)
		
		# ── Load configuration ──────────────────────────────────────────────
		infra_config_path=os.path.join(os.path.dirname(os.path.dirname(__file__)), 'config', 'infra_config',
									   'infra_config.yaml')
		with open(infra_config_path, 'r') as config_file:
			infra_config=yaml.safe_load(config_file)
		
		# Project settings from config (with context override)
		project_name=self.node.try_get_context('project_name') or infra_config.get('project_name', 'ominsights')
		environment=self.node.try_get_context('environment') or infra_config.get('environment', 'dev')
		
		# Lambda settings from config
		lambda_config=infra_config.get('lambdas', {}).get('worker', {})
		memory_mb=lambda_config.get('memory_mb', 1024)
		timeout_seconds=lambda_config.get('timeout_seconds', 300)
		reserved_concurrency=lambda_config.get('reserved_concurrency', 20)
		ephemeral_storage_mb=lambda_config.get('ephemeral_storage_mb', 4096)
		batch_size=lambda_config.get('batch_size', 5)
		max_batching_window=lambda_config.get('max_batching_window_seconds', 30)
		
		# Bucket settings from config
		buckets_config=infra_config.get('buckets', {})
		documents_bucket=buckets_config.get('documents', 'ominsights-documents')
		vectors_bucket=buckets_config.get('vectors', 'ominsights-vectors')
		
		# S3 Vectors settings
		s3_vectors_config=infra_config.get('s3_vectors', {})
		s3_vectors_enabled=s3_vectors_config.get('enabled', False)
		
		# ── Environment variables ───────────────────────────────────────────
		env_vars={"MONGODB_URI": "${MONGODB_URI}",  # Set via SSM or Secrets Manager
				  "AWS_REGION": self.region, "ENVIRONMENT": environment, "LOG_LEVEL": "INFO",
				  "S3_DOCUMENTS_BUCKET": documents_bucket, "S3_VECTORS_BUCKET": vectors_bucket,
				  "S3_VECTORS_ENABLED": str(s3_vectors_enabled).lower(),
				  "EMBEDDING_PROVIDER": "openai",
				  "OPENAI_EMBEDDING_MODEL": "text-embedding-3-small",
				  "EMBEDDING_DIMENSIONS": "1536",
				  "OPENAI_API_KEY_SECRET_NAME": "ominsights/prod/openai-api-key",
				  # Bedrock settings for explicit provider override.
				  "BEDROCK_MODEL_ID": "amazon.titan-embed-text-v2:0", "BEDROCK_DIMENSIONS": "1024", }
		
		# ── Create Worker Lambda ────────────────────────────────────────────
		worker_name=lambda_config.get('name', 'file-worker')
		
		# Build filesystem config if EFS is provided
		filesystem=None
		if efs_file_system and efs_access_point:
			efs_mount_path=infra_config.get('efs', {}).get('mount_path', '/mnt/efs')
			filesystem=lambda_.FileSystem.from_efs_access_point(efs_access_point, efs_mount_path, )
		
		self.worker_lambda=lambda_.DockerImageFunction(self, "WorkerLambda",
													   function_name=f"{project_name}-{worker_name}-{environment}",
													   code=lambda_.DockerImageCode.from_ecr(repository=repository,
																							 tag_or_digest=image_tag,
																							 cmd=[
																								 "file_processor.src.worker_handler.lambda_handler"], ),
													   timeout=Duration.seconds(timeout_seconds), memory_size=memory_mb,
													   ephemeral_storage_size=Size.mebibytes(ephemeral_storage_mb),
													   reserved_concurrent_executions=reserved_concurrency,
													   role=lambda_role, log_retention=logs.RetentionDays.ONE_WEEK,
													   environment=env_vars, vpc=vpc,
													   security_groups=[lambda_security_group], filesystem=filesystem, )
		
		# ── Ensure Lambda waits for EFS ─────────────────────────────────────
		if efs_file_system:
			self.worker_lambda.node.add_dependency(efs_file_system)
		if efs_access_point:
			self.worker_lambda.node.add_dependency(efs_access_point)
		
		# ── Grant permissions ───────────────────────────────────────────────
		# Worker needs to consume from worker queue
		worker_queue.grant_consume_messages(self.worker_lambda)
		
		# ── Add SQS trigger ─────────────────────────────────────────────────
		self.worker_lambda.add_event_source(SqsEventSource(worker_queue, batch_size=batch_size,
														   max_batching_window=Duration.seconds(max_batching_window),
														   report_batch_item_failures=True, ))
		
		# ── Outputs ─────────────────────────────────────────────────────────
		CfnOutput(self, "WorkerLambdaArn", value=self.worker_lambda.function_arn)
		CfnOutput(self, "WorkerLambdaName", value=self.worker_lambda.function_name)
