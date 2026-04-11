# file_processor/infrastructure/router_lambda_stack.py
"""
Router Lambda CDK Stack.

Creates the Router Lambda for gate validation:
- Lightweight Lambda (256 MB, 30s timeout)
- Triggered by Input SQS (from Business Service)
- Forwards validated messages to Worker SQS

Config-driven design:
- All settings from infra_config.yaml
- Naming: {project_name}-{component}-{environment}
- Vertical-agnostic (vertical determined by message content)

Architecture:
┌─────────────────────────────────────────────────────────────────────────────┐
│  Business Service                                                            │
│       │                                                                      │
│       ▼                                                                      │
│  ┌─────────────┐                                                            │
│  │  Input SQS  │  ← Business Service sends metadata here                    │
│  └──────┬──────┘                                                            │
│         │                                                                    │
│         ▼                                                                    │
│  ┌─────────────────────────────────────┐                                    │
│  │         ROUTER LAMBDA               │  ← This stack creates this         │
│  │  • Validate message format          │                                    │
│  │  • Load vertical-specific limits    │                                    │
│  │  • Check duplicates (MongoDB)       │                                    │
│  │  • Check storage limits             │                                    │
│  │  • Check rate limits                │                                    │
│  │  • Verify S3 file exists            │                                    │
│  └──────┬──────────────────────────────┘                                    │
│         │                                                                    │
│         │ If valid                                                           │
│         ▼                                                                    │
│  ┌─────────────┐                                                            │
│  │  Worker SQS │  ← Created by this stack                                   │
│  └─────────────┘                                                            │
└─────────────────────────────────────────────────────────────────────────────┘
"""
import os

import yaml
from aws_cdk import (Stack, Duration, CfnOutput, aws_lambda as lambda_, aws_logs as logs, aws_iam as iam,
					 aws_ec2 as ec2, aws_sqs as sqs, )
from aws_cdk.aws_lambda_event_sources import SqsEventSource
from constructs import Construct


class RouterLambdaStack(Stack):
	"""
	CDK Stack for Router Lambda.
	
	Creates:
	- Router Lambda (gate validation)
	- Worker SQS Queue (FIFO for ordered processing)
	- Worker DLQ (for failed messages)
	
	All settings from infra_config.yaml - nothing hardcoded.
	"""
	
	def __init__(self, scope: Construct, construct_id: str, vpc: ec2.Vpc, lambda_role: iam.Role, repository,
				 image_tag: str, input_queue: sqs.Queue, lambda_security_group: ec2.SecurityGroup, **kwargs, ) -> None:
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
		lambda_config=infra_config.get('lambdas', {}).get('router', {})
		memory_mb=lambda_config.get('memory_mb', 256)
		timeout_seconds=lambda_config.get('timeout_seconds', 30)
		reserved_concurrency=lambda_config.get('reserved_concurrency', 100)
		batch_size=lambda_config.get('batch_size', 10)
		max_batching_window=lambda_config.get('max_batching_window_seconds', 5)
		
		# Queue settings from config
		queue_config=infra_config.get('queues', {}).get('worker', {})
		worker_queue_name=queue_config.get('name', 'file-worker-queue')
		worker_visibility_timeout=queue_config.get('visibility_timeout_seconds', 330)
		worker_retention_days=queue_config.get('retention_days', 4)
		dlq_retention_days=queue_config.get('dlq_retention_days', 14)
		max_receive_count=queue_config.get('max_receive_count', 3)
		
		# ── Create Worker SQS Queue (FIFO) ──────────────────────────────────
		# FIFO queue ensures ordered processing per business_id
		worker_dlq=sqs.Queue(self, "WorkerDLQ", queue_name=f"{project_name}-{worker_queue_name}-dlq-{environment}.fifo",
							 fifo=True, content_based_deduplication=True,
							 retention_period=Duration.days(dlq_retention_days), )
		
		self.worker_queue=sqs.Queue(self, "WorkerQueue",
									queue_name=f"{project_name}-{worker_queue_name}-{environment}.fifo", fifo=True,
									content_based_deduplication=True,
									visibility_timeout=Duration.seconds(worker_visibility_timeout),
									dead_letter_queue=sqs.DeadLetterQueue(max_receive_count=max_receive_count,
																		  queue=worker_dlq, ), )
		
		# ── Create Router Lambda ────────────────────────────────────────────
		router_name=lambda_config.get('name', 'file-router')
		
		self.router_lambda=lambda_.DockerImageFunction(self, "RouterLambda",
													   function_name=f"{project_name}-{router_name}-{environment}",
													   code=lambda_.DockerImageCode.from_ecr(repository=repository,
																							 tag_or_digest=image_tag,
																							 cmd=[
																								 "file_processor.src.router_handler.lambda_handler"], ),
													   timeout=Duration.seconds(timeout_seconds), memory_size=memory_mb,
													   reserved_concurrent_executions=reserved_concurrency,
													   role=lambda_role, log_retention=logs.RetentionDays.ONE_WEEK,
													   environment={"WORKER_QUEUE_URL": self.worker_queue.queue_url,
																	"MONGODB_URI": "${MONGODB_URI}",
																	# Set via SSM or Secrets Manager
																	"AWS_REGION": self.region,
																	"ENVIRONMENT": environment, "LOG_LEVEL": "INFO", },
													   vpc=vpc, security_groups=[lambda_security_group], )
		
		# ── Grant permissions ───────────────────────────────────────────────
		# Router needs to consume from input queue
		input_queue.grant_consume_messages(self.router_lambda)
		
		# Router needs to send to worker queue
		self.worker_queue.grant_send_messages(self.router_lambda)
		
		# ── Add SQS trigger ─────────────────────────────────────────────────
		self.router_lambda.add_event_source(SqsEventSource(input_queue, batch_size=batch_size,
														   max_batching_window=Duration.seconds(max_batching_window),
														   report_batch_item_failures=True, ))
		
		# ── Outputs ─────────────────────────────────────────────────────────
		CfnOutput(self, "RouterLambdaArn", value=self.router_lambda.function_arn)
		CfnOutput(self, "RouterLambdaName", value=self.router_lambda.function_name)
		CfnOutput(self, "WorkerQueueUrl", value=self.worker_queue.queue_url)
		CfnOutput(self, "WorkerQueueArn", value=self.worker_queue.queue_arn)
		CfnOutput(self, "WorkerDLQUrl", value=worker_dlq.queue_url)