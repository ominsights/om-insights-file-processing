"""
Base Infrastructure Stack for File Processing.

Creates shared resources used by Router and Worker Lambda stacks:
- VPC with private subnets and VPC endpoints
- EFS for model storage
- S3 bucket for documents
- SQS queues (input + worker) - config-driven, vertical-agnostic
- Lambda execution role with required permissions
- DynamoDB tables (legacy, file processing uses MongoDB)

Vertical-agnostic design: Queue architecture is the same for all verticals.
Vertical-specific behavior comes from message content + verticals_config.yaml.
"""
import os

import yaml
from aws_cdk import (Stack, aws_ec2 as ec2, aws_sqs as sqs, aws_s3 as s3, aws_iam as iam, aws_efs as efs,
					 aws_dynamodb as dynamodb, Duration, RemovalPolicy, CfnOutput)
from constructs import Construct


class BaseInfrastructureStack(Stack):
	
	def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
		super().__init__(scope, construct_id, **kwargs)
		
		# ── Load Config ─────────────────────────────────────────────────────
		config_path=os.path.join(os.path.dirname(os.path.dirname(__file__)), 'config', 'infra_config',
								 'infra_config.yaml')
		with open(config_path, "r") as config_file:
			self.config=yaml.safe_load(config_file)
		
		self.tables={}
		
		# Allow context override via cdk.json or CLI
		self.project_name=self.node.try_get_context('project_name') or self.config["project_name"]
		self.env_name=self.node.try_get_context('environment') or self.config["environment"]
		
		# ── Create VPC ──────────────────────────────────────────────────────
		self.vpc=self._create_vpc()
		
		# ── Create EFS ──────────────────────────────────────────────────────
		self.efs_file_system, self.efs_access_point, self.lambda_security_group=self._create_efs()
		
		# ── Create S3 Bucket ────────────────────────────────────────────────
		self.file_bucket=self._create_s3_bucket()
		
		# ── Create SQS Queues (Config-Driven) ───────────────────────────────
		# Single input queue + single worker queue (vertical-agnostic)
		self.input_queue, self.input_dlq=self._create_input_queue()
		self.worker_queue, self.worker_dlq=self._create_worker_queue()
		
		# ── Create Lambda Role ──────────────────────────────────────────────
		self.lambda_role=self._create_lambda_execution_role()
		
		# ── Create DynamoDB Tables (Legacy) ─────────────────────────────────
		self.file_metadata_table=self._create_or_reuse_dynamodb_table()
		
		# Create additional tables from config
		self.table_names=self.config.get("tables", [])
		for table_name in self.table_names:
			table=self._create_processing_lambdas_dynamodb_table(table_name)
			self.tables[table_name]=table
			CfnOutput(self, f"{table_name.capitalize()}TableName", value=table.table_name)
		
		# ── Outputs ─────────────────────────────────────────────────────────
		CfnOutput(self, "BucketName", value=self.file_bucket.bucket_name)
		CfnOutput(self, "LambdaRoleArn", value=self.lambda_role.role_arn)
		CfnOutput(self, "FileMetadataTableName", value=self.file_metadata_table.table_name)
	
	# ── VPC ─────────────────────────────────────────────────────────────────
	
	def _create_vpc(self) -> ec2.Vpc:
		"""Create a cost-effective VPC with private subnets and VPC Endpoints."""
		vpc_config=self.config.get("vpc", {})
		nat_gateway_enabled=self.node.try_get_context("nat_gateway_enabled")=="true"
		
		vpc=ec2.Vpc(self, "OmInsightsVpc", max_azs=vpc_config.get("max_azs", 2),
					nat_gateways=1 if nat_gateway_enabled else vpc_config.get("nat_gateways", 0), subnet_configuration=[
				ec2.SubnetConfiguration(name="PublicSubnet", subnet_type=ec2.SubnetType.PUBLIC, cidr_mask=24),
				ec2.SubnetConfiguration(name="PrivateSubnet", subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS,
										cidr_mask=24), ])
		
		# Gateway Endpoints (Free)
		vpc.add_gateway_endpoint("S3Endpoint", service=ec2.GatewayVpcEndpointAwsService.S3)
		vpc.add_gateway_endpoint("DynamoDBEndpoint", service=ec2.GatewayVpcEndpointAwsService.DYNAMODB)
		
		return vpc
	
	# ── S3 ──────────────────────────────────────────────────────────────────
	
	def _create_s3_bucket(self) -> s3.IBucket:
		"""Create or import an S3 bucket for file uploads."""
		buckets_config=self.config.get("buckets", {})
		bucket_name=buckets_config.get("documents") or self.config.get("bucket_name", "ominsights-documents")
		
		try:
			return s3.Bucket.from_bucket_name(self, "ExistingFileBucket", bucket_name)
		except Exception:
			return s3.Bucket(self, "FileUploadBucket", bucket_name=bucket_name, removal_policy=RemovalPolicy.RETAIN,
							 auto_delete_objects=False, versioned=True)
	
	# ── SQS Queues (Config-Driven) ──────────────────────────────────────────
	
	def _create_input_queue(self) -> tuple[sqs.Queue, sqs.Queue]:
		"""
		Create the input queue (Business Service → Router).
		
		Single queue for all verticals - vertical determined by message content.
		Config-driven from infra_config.yaml.
		"""
		queue_config=self.config.get("queues", {}).get("input", {})
		queue_name=f"{self.project_name}-{queue_config.get('name', 'file-input-queue')}-{self.env_name}"
		dlq_name=f"{queue_name}-dlq"
		
		# Create DLQ
		dlq=sqs.Queue(self, "FileInputDLQ", queue_name=dlq_name,
					  retention_period=Duration.days(queue_config.get("dlq_retention_days", 14)),
					  removal_policy=RemovalPolicy.RETAIN)
		
		# Create main queue
		queue=sqs.Queue(self, "FileInputQueue", queue_name=queue_name,
						visibility_timeout=Duration.seconds(queue_config.get("visibility_timeout_seconds", 60)),
						retention_period=Duration.days(queue_config.get("retention_days", 4)),
						dead_letter_queue=sqs.DeadLetterQueue(
							max_receive_count=queue_config.get("max_receive_count", 3), queue=dlq))
		
		CfnOutput(self, "FileInputQueueUrl", value=queue.queue_url)
		CfnOutput(self, "FileInputQueueArn", value=queue.queue_arn)
		CfnOutput(self, "FileInputDLQUrl", value=dlq.queue_url)
		
		return queue, dlq
	
	def _create_worker_queue(self) -> tuple[sqs.Queue, sqs.Queue]:
		"""
		Create the worker queue (Router → Worker).
		
		FIFO queue for ordered processing. Single queue for all verticals.
		Config-driven from infra_config.yaml.
		"""
		queue_config=self.config.get("queues", {}).get("worker", {})
		is_fifo=queue_config.get("fifo", True)
		
		base_name=f"{self.project_name}-{queue_config.get('name', 'file-worker-queue')}-{self.env_name}"
		queue_name=f"{base_name}.fifo" if is_fifo else base_name
		dlq_name=f"{base_name}-dlq.fifo" if is_fifo else f"{base_name}-dlq"
		
		# Create DLQ
		dlq=sqs.Queue(self, "FileWorkerDLQ", queue_name=dlq_name, fifo=is_fifo,
					  retention_period=Duration.days(queue_config.get("dlq_retention_days", 14)),
					  removal_policy=RemovalPolicy.RETAIN)
		
		# Create main queue
		queue_props={"queue_name": queue_name, "fifo": is_fifo,
					 "visibility_timeout": Duration.seconds(queue_config.get("visibility_timeout_seconds", 330)),
					 "retention_period": Duration.days(queue_config.get("retention_days", 4)),
					 "dead_letter_queue": sqs.DeadLetterQueue(
						 max_receive_count=queue_config.get("max_receive_count", 3), queue=dlq)}
		
		if is_fifo:
			queue_props["content_based_deduplication"]=queue_config.get("content_based_deduplication", True)
		
		queue=sqs.Queue(self, "FileWorkerQueue", **queue_props)
		
		CfnOutput(self, "FileWorkerQueueUrl", value=queue.queue_url)
		CfnOutput(self, "FileWorkerQueueArn", value=queue.queue_arn)
		CfnOutput(self, "FileWorkerDLQUrl", value=dlq.queue_url)
		
		return queue, dlq
	
	# ── Lambda Role ─────────────────────────────────────────────────────────
	
	def _create_lambda_execution_role(self) -> iam.Role:
		"""Create a Lambda execution role with required permissions."""
		iam_config=self.config.get("iam", {})
		managed_policies=iam_config.get("managed_policies", ["service-role/AWSLambdaBasicExecutionRole",
															 "service-role/AWSLambdaVPCAccessExecutionRole",
															 "AmazonS3FullAccess", "AmazonSQSFullAccess",
															 "CloudWatchLogsFullAccess", ])
		
		lambda_role=iam.Role(self, "LambdaExecutionRole", assumed_by=iam.ServicePrincipal("lambda.amazonaws.com"),
							 managed_policies=[iam.ManagedPolicy.from_aws_managed_policy_name(policy) for policy in
											   managed_policies])
		
		# Lambda Invoke permissions
		lambda_role.add_to_policy(iam.PolicyStatement(actions=["lambda:InvokeFunction"], resources=[
			f"arn:aws:lambda:{self.region}:{self.account}:function:*"], effect=iam.Effect.ALLOW))
		
		# EFS permissions
		lambda_role.add_to_policy(iam.PolicyStatement(
			actions=["elasticfilesystem:ClientMount", "elasticfilesystem:ClientWrite",
					 "elasticfilesystem:ClientRootAccess"], resources=[self.efs_file_system.file_system_arn],
			effect=iam.Effect.ALLOW))
		
		# PassRole permission
		lambda_role.add_to_policy(
			iam.PolicyStatement(actions=["iam:PassRole"], resources=[lambda_role.role_arn], effect=iam.Effect.ALLOW))
		
		# AOSS permissions
		lambda_role.add_to_policy(iam.PolicyStatement(
			actions=["aoss:APIAccessAll", "aoss:BatchGetCollection", "aoss:BatchGetIndex", "aoss:CreateIndex",
					 "aoss:UpdateIndex", "aoss:DeleteIndex", "aoss:IngestDocuments", "aoss:Search", ], resources=["*"],
			effect=iam.Effect.ALLOW))
		
		# S3 Vectors permissions (Phase 1 dual-write)
		lambda_role.add_to_policy(iam.PolicyStatement(
			actions=["s3vectors:CreateVectorBucket", "s3vectors:DeleteVectorBucket", "s3vectors:GetVectorBucket",
					 "s3vectors:ListVectorBuckets", "s3vectors:CreateVectorIndex", "s3vectors:DeleteVectorIndex",
					 "s3vectors:GetVectorIndex", "s3vectors:ListVectorIndexes", "s3vectors:PutVectors",
					 "s3vectors:GetVectors", "s3vectors:DeleteVectors", "s3vectors:ListVectors",
					 "s3vectors:QueryVectors", ], resources=["*"], effect=iam.Effect.ALLOW))
		
		# Bedrock permissions
		lambda_role.add_to_policy(
			iam.PolicyStatement(actions=["bedrock:InvokeModel"], resources=["*"], effect=iam.Effect.ALLOW))
		
		# SSM and Secrets Manager
		lambda_role.add_to_policy(
			iam.PolicyStatement(actions=["ssm:GetParameter", "secretsmanager:GetSecretValue"], resources=["*"],
								effect=iam.Effect.ALLOW))
		
		return lambda_role
	
	# ── EFS ─────────────────────────────────────────────────────────────────
	
	def _create_efs(self):
		"""Creates an EFS File System and an Access Point for Lambda."""
		efs_config=self.config.get("efs", {})
		
		file_system=efs.FileSystem(self, "OmInsightsEFS", vpc=self.vpc,
								   lifecycle_policy=efs.LifecyclePolicy.AFTER_7_DAYS,
								   removal_policy=RemovalPolicy.RETAIN, )
		
		access_point=file_system.add_access_point("OmInsightsEFSAccessPoint", path="/models",
												  create_acl=efs.Acl(owner_uid="1001", owner_gid="1001",
																	 permissions="755"),
												  posix_user=efs.PosixUser(uid="1001", gid="1001"), )
		
		lambda_security_group=ec2.SecurityGroup(self, "LambdaEfsSecurityGroup", vpc=self.vpc,
												description="Security group for Lambda functions accessing EFS",
												allow_all_outbound=True)
		
		file_system.connections.allow_default_port_from(lambda_security_group)
		
		lambda_security_group.add_ingress_rule(peer=lambda_security_group, connection=ec2.Port.tcp(443),
											   description="Allow Lambda to communicate with OpenSearch over HTTPS")
		
		CfnOutput(self, "EFSFileSystemId", value=file_system.file_system_id)
		CfnOutput(self, "EFSAccessPointId", value=access_point.access_point_id)
		CfnOutput(self, "LambdaSecurityGroupId", value=lambda_security_group.security_group_id)
		
		return file_system, access_point, lambda_security_group
	
	# ── DynamoDB (Legacy) ───────────────────────────────────────────────────
	
	def _create_or_reuse_dynamodb_table(self) -> dynamodb.ITable:
		"""Reuse if table exists, otherwise create a new table."""
		table_name=self.config.get("table_name", "om-insights-file-metadata")
		dynamodb_config=self.config.get("dynamodb", {})
		
		try:
			existing_table=dynamodb.Table.from_table_name(self, "ExistingFileMetadataTable", table_name)
			CfnOutput(self, "DynamoDBTableStatus", value=f"Reusing existing table: {table_name}")
			return existing_table
		except Exception:
			read_capacity=dynamodb_config.get("read_capacity", 5)
			write_capacity=dynamodb_config.get("write_capacity", 5)
			min_cap=dynamodb_config.get("min_scaling", 5)
			max_cap=dynamodb_config.get("max_scaling", 100)
			
			new_table=dynamodb.Table(self, "FileProcessingMetadata", table_name=table_name,
									 partition_key=dynamodb.Attribute(name="business_id",
																	  type=dynamodb.AttributeType.STRING),
									 sort_key=dynamodb.Attribute(name="file_id", type=dynamodb.AttributeType.STRING),
									 billing_mode=dynamodb.BillingMode.PROVISIONED, read_capacity=read_capacity,
									 write_capacity=write_capacity, removal_policy=RemovalPolicy.RETAIN,
									 time_to_live_attribute="ttl", )
			
			read_scaling=new_table.auto_scale_read_capacity(min_capacity=min_cap, max_capacity=max_cap)
			read_scaling.scale_on_utilization(target_utilization_percent=70)
			
			write_scaling=new_table.auto_scale_write_capacity(min_capacity=min_cap, max_capacity=max_cap)
			write_scaling.scale_on_utilization(target_utilization_percent=70)
			
			CfnOutput(self, "DynamoDBTableStatus", value=f"Created new table: {table_name}")
			new_table.grant_read_write_data(self.lambda_role)
			
			return new_table
	
	def _create_processing_lambdas_dynamodb_table(self, table_name: str) -> dynamodb.ITable:
		"""Dynamically create or reuse a DynamoDB table based on config."""
		full_table_name=f"om-insights-{table_name}-table"
		dynamodb_config=self.config.get("dynamodb", {})
		
		try:
			existing_table=dynamodb.Table.from_table_name(self, f"Existing{table_name.capitalize()}Table",
														  full_table_name)
			CfnOutput(self, f"{table_name.capitalize()}TableStatus", value=f"Reusing: {full_table_name}")
			return existing_table
		except Exception:
			read_capacity=dynamodb_config.get("read_capacity", 5)
			write_capacity=dynamodb_config.get("write_capacity", 5)
			min_cap=dynamodb_config.get("min_scaling", 5)
			max_cap=dynamodb_config.get("max_scaling", 100)
			
			new_table=dynamodb.Table(self, f"{table_name.capitalize()}Table", table_name=full_table_name,
									 partition_key=dynamodb.Attribute(name="business_id",
																	  type=dynamodb.AttributeType.STRING),
									 sort_key=dynamodb.Attribute(name="timestamp", type=dynamodb.AttributeType.STRING),
									 billing_mode=dynamodb.BillingMode.PROVISIONED, read_capacity=read_capacity,
									 write_capacity=write_capacity, removal_policy=RemovalPolicy.RETAIN,
									 time_to_live_attribute="ttl", )
			
			read_scaling=new_table.auto_scale_read_capacity(min_capacity=min_cap, max_capacity=max_cap)
			read_scaling.scale_on_utilization(target_utilization_percent=70)
			
			write_scaling=new_table.auto_scale_write_capacity(min_capacity=min_cap, max_capacity=max_cap)
			write_scaling.scale_on_utilization(target_utilization_percent=70)
			
			CfnOutput(self, f"{table_name.capitalize()}TableStatus", value=f"Created: {full_table_name}")
			new_table.grant_read_write_data(self.lambda_role)
			
			return new_table