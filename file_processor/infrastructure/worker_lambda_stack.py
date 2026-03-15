# file_processor/infrastructure/worker_lambda_stack.py
"""
Worker Lambda CDK Stack.

Creates the Worker Lambda for document processing:
- Heavy Lambda (1024 MB, 5 min timeout)
- Triggered by Worker SQS (from Router Lambda)
- Processes: download → parse → chunk → embed → store

Architecture (from FILE_PROCESSING_DESIGN_DECISION.md):
┌─────────────────────────────────────────────────────────────────────────────┐
│  ┌─────────────┐                                                            │
│  │  Worker SQS │  ← Router Lambda sends validated messages here             │
│  └──────┬──────┘                                                            │
│         │                                                                    │
│         ▼                                                                    │
│  ┌─────────────────────────────────────┐                                    │
│  │         WORKER LAMBDA               │  ← This stack creates this         │
│  │  • Download from S3                 │                                    │
│  │  • Parse (LlamaParse)               │                                    │
│  │  • Chunk (header-based)             │                                    │
│  │  • Embed (Bedrock Titan)            │                                    │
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
	
	Lambda Specs (from design doc):
	- Memory: 1024 MB
	- Timeout: 5 min (300 sec)
	- Concurrency: 20
	- Ephemeral Storage: 4 GB (for large documents)
	"""
	
	def __init__(self, scope: Construct, construct_id: str, vpc: ec2.Vpc, lambda_role: iam.Role, repository,
			image_tag: str, worker_queue: sqs.Queue, lambda_security_group: ec2.SecurityGroup,
			efs_file_system: efs.FileSystem = None, efs_access_point: efs.AccessPoint = None, **kwargs) -> None:
		super().__init__(scope, construct_id, **kwargs)
		
		# ── Load configuration ──────────────────────────────────────────────
		config_path=os.path.join(os.path.dirname(os.path.dirname(__file__)), 'config', 'processing_lambdas_config',
			'document_worker_config.yaml')
		with open(config_path, 'r') as config_file:
			config=yaml.safe_load(config_file)
		
		project_name=self.node.try_get_context('project_name') or 'ominsights'
		environment=self.node.try_get_context('environment') or 'dev'
		
		# ── Lambda configuration ────────────────────────────────────────────
		lambda_config=config.get("lambda", {})
		memory_mb=lambda_config.get("memory_mb", 1024)
		timeout_seconds=lambda_config.get("timeout_seconds", 300)
		reserved_concurrency=lambda_config.get("reserved_concurrency", 20)
		
		# ── Environment variables ───────────────────────────────────────────
		env_vars={"MONGODB_URI": "${MONGODB_URI}",  # Set via SSM or Secrets Manager
			"AWS_REGION": self.region, "LOG_LEVEL": "INFO",
			"S3_DOCUMENTS_BUCKET": config.get("s3", {}).get("documents_bucket", "ominsights-documents"),
			"S3_VECTORS_BUCKET": config.get("s3_vectors", {}).get("bucket", "ominsights-vectors"),
			"S3_VECTORS_ENABLED": str(config.get("s3_vectors", {}).get("enabled", False)).lower(),
			"BEDROCK_MODEL_ID": config.get("bedrock", {}).get("model_id", "amazon.titan-embed-text-v2:0"),
			"BEDROCK_DIMENSIONS": str(config.get("bedrock", {}).get("dimensions", 1024)), }
		
		# Add LlamaParse API key if configured
		llamaparse_param=config.get("llamaparse", {}).get("api_key_param")
		if llamaparse_param:
			env_vars["LLAMAPARSE_API_KEY_PARAM"]=llamaparse_param
		
		# ── Create Worker Lambda ────────────────────────────────────────────
		# Build filesystem config if EFS is provided
		filesystem=None
		if efs_file_system and efs_access_point:
			filesystem=lambda_.FileSystem.from_efs_access_point(efs_access_point, "/mnt/efs")
		
		self.worker_lambda=lambda_.DockerImageFunction(self, "WorkerLambda",
			function_name=f"{project_name}-document-worker-{environment}",
			code=lambda_.DockerImageCode.from_ecr(repository=repository, tag_or_digest=image_tag,
				cmd=["file_processor.src.processing_lambdas.worker.handler.lambda_handler"], ),
			timeout=Duration.seconds(timeout_seconds), memory_size=memory_mb,
			ephemeral_storage_size=Size.mebibytes(4096),  # 4 GB for large documents
			reserved_concurrent_executions=reserved_concurrency, role=lambda_role,
			log_retention=logs.RetentionDays.ONE_WEEK, environment=env_vars, vpc=vpc,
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
		self.worker_lambda.add_event_source(
			SqsEventSource(worker_queue, batch_size=5,  # Process up to 5 documents per invocation
				max_batching_window=Duration.seconds(30), report_batch_item_failures=True,
				# Enable partial batch response
			))
		
		# ── Outputs ─────────────────────────────────────────────────────────
		CfnOutput(self, "WorkerLambdaArn", value=self.worker_lambda.function_arn)
		CfnOutput(self, "WorkerLambdaName", value=self.worker_lambda.function_name)