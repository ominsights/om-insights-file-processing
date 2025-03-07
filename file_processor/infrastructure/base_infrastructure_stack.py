import os
from aws_cdk import (
    Stack,
    aws_ec2 as ec2,
    aws_sqs as sqs,
    aws_s3 as s3,
    aws_iam as iam,
    aws_s3_notifications as s3n,
    aws_dynamodb as dynamodb,
    Duration,
    RemovalPolicy,
    CfnOutput
)
from constructs import Construct
import yaml

# ✅ Construct the correct path to `config.yaml`
config_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'config', 'routing_config.yaml')

# ✅ Load Configuration from YAML File
with open(config_path, "r") as config_file:
    CONFIG = yaml.safe_load(config_file)
class BaseInfrastructureStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)
        # ✅ Load Config Values
        project_name = self.node.try_get_context('project_name') or CONFIG["project_name"]
        environment = self.node.try_get_context('environment') or CONFIG["environment"]
        # ✅ Create a VPC
        self.vpc = ec2.Vpc(
            self,
            "OmInsightsVpc",
            max_azs=2,
            nat_gateways=1,
            subnet_configuration=[
                ec2.SubnetConfiguration(name="PublicSubnet", subnet_type=ec2.SubnetType.PUBLIC, cidr_mask=24),
                ec2.SubnetConfiguration(name="PrivateSubnet", subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS,
                                        cidr_mask=24),
            ]
        )

        # ✅ Create the S3 Bucket
        bucket_name = "om-insights-file-uploads-dev"
        self.file_bucket = s3.Bucket(
            self,
            "FileUploadBucket",
            bucket_name=bucket_name,
            removal_policy=RemovalPolicy.RETAIN,
            auto_delete_objects=False,
            versioned=True
        )

        # ✅ Define Regions and Subscription Tiers
        regions = ["guntur", "hyderabad", "vizag"]
        subscription_tiers = ["free", "basic", "pro"]

        self.sqs_queues = {}

        # ✅ Create an SQS queue + DLQ for each (region + subscription)
        for region in regions:
            for tier in subscription_tiers:
                queue_name = f"{region}-{tier}-file-processing-queue"
                dlq_name = f"{queue_name}-DLQ"

                # ✅ Create Dead Letter Queue (DLQ)
                dlq = sqs.Queue(
                    self,
                    dlq_name,
                    queue_name=dlq_name,
                    retention_period=Duration.days(7),  # ✅ Retain messages for 7 days
                    removal_policy=RemovalPolicy.RETAIN
                )
                # ✅ Convert DLQ to IQueue explicitly
                dlq_as_interface = sqs.Queue.from_queue_arn(
                    self, f"{dlq_name}-ref", dlq.queue_arn
                )
                # ✅ Check if the queue already exists
                existing_queue = sqs.Queue.from_queue_arn(
                    self, f"{queue_name}-ref", f"arn:aws:sqs:{self.region}:{self.account}:{queue_name}"
                )
                if existing_queue:
                    self.sqs_queues[queue_name] = existing_queue
                else:
                    self.sqs_queues[queue_name] = sqs.Queue(
                        self,
                        queue_name,
                        queue_name=queue_name,
                        retention_period=Duration.days(4),
                        visibility_timeout=Duration.seconds(30),
                        dead_letter_queue=sqs.DeadLetterQueue(
                            max_receive_count=2,
                            queue=dlq_as_interface
                        )
                    )

                # ✅ Attach S3 Event Notifications to SQS Queue
                self.file_bucket.add_event_notification(
                    s3.EventType.OBJECT_CREATED,
                    s3n.SqsDestination(self.sqs_queues[queue_name]),
                    s3.NotificationKeyFilter(prefix=f"{region}/{tier}/")
                )

        self.lambda_role = iam.Role(
            self,
            "LambdaExecutionRole",
            assumed_by=iam.ServicePrincipal("lambda.amazonaws.com"),
            managed_policies=[
                iam.ManagedPolicy.from_aws_managed_policy_name("service-role/AWSLambdaBasicExecutionRole"),
                # ✅ Basic Lambda Execution
                iam.ManagedPolicy.from_aws_managed_policy_name("service-role/AWSLambdaVPCAccessExecutionRole"),
                # ✅ VPC Access
                iam.ManagedPolicy.from_aws_managed_policy_name("AWSLambda_FullAccess"),  # ✅ Full Lambda Access
                iam.ManagedPolicy.from_aws_managed_policy_name("AmazonSSMFullAccess"),  # ✅ Full Parameter Store Access
                iam.ManagedPolicy.from_aws_managed_policy_name("AmazonS3FullAccess"),  # ✅ Full S3 Access
                iam.ManagedPolicy.from_aws_managed_policy_name("AmazonDynamoDBFullAccess"),  # ✅ Full DynamoDB Access
                iam.ManagedPolicy.from_aws_managed_policy_name("AmazonSQSFullAccess"),  # ✅ Full SQS Access
                iam.ManagedPolicy.from_aws_managed_policy_name("CloudWatchFullAccess"), # ✅ Full CloudWatch Logging Access
                iam.ManagedPolicy.from_aws_managed_policy_name("AWSBatchFullAccess"),  # ✅ Full AWS Batch Access
                iam.ManagedPolicy.from_aws_managed_policy_name("CloudWatchLogsFullAccess")
            ]
        )

        # ✅ Add Lambda Invoke Permissions for ALL Functions (including future ones)
        self.lambda_role.add_to_policy(
            iam.PolicyStatement(
                actions=["lambda:InvokeFunction"],
                resources=[
                    f"arn:aws:lambda:{self.region}:{self.account}:function:*",  # ✅ Allows invoking ANY Lambda function
                ],
                effect=iam.Effect.ALLOW
            )
        )

        # ✅ Add Full IAM PassRole Permission for Lambda
        self.lambda_role.add_to_policy(
            iam.PolicyStatement(
                actions=["iam:PassRole"],
                resources=[self.lambda_role.role_arn],  # ✅ Allow Lambda to assume roles it needs
                effect=iam.Effect.ALLOW
            )
        )
        # ✅ Create Worker SQS Queues Dynamically from Config (Lowercase queue names)
        self.worker_queues = {}
        for queue_name, queue_id in CONFIG["queues"].items():
            queue_name = queue_name.lower()  # Ensure lowercase
            self.worker_queues[queue_name] = sqs.Queue(
                self, f"{queue_id}Queue",  # No capitalization
                queue_name=f"{project_name}-{queue_id.lower()}-{environment}",  # Ensure lowercase
                visibility_timeout=Duration.seconds(60)
            )

        # ✅ Dynamodb Table Creation (Modular - Use if Exists, Otherwise Create)
        table_name = "om-insights-file-metadata"

        # Check if the table already exists
        existing_table = dynamodb.Table.from_table_name(self, "ExistingFileMetadataTable", table_name)

        if existing_table:
            self.file_metadata_table = existing_table
            CfnOutput(self, "DynamoDBTableStatus", value=f"Reusing existing table: {table_name}")
        else:
            # ✅ Create New Table with Optimized Schema
            self.file_metadata_table = dynamodb.Table(
                self,
                "FileProcessingMetadata",
                table_name=table_name,
                partition_key=dynamodb.Attribute(name="business_id", type=dynamodb.AttributeType.STRING),
                sort_key=dynamodb.Attribute(name="file_id", type=dynamodb.AttributeType.STRING),
                # Supports multiple file entries
                billing_mode=dynamodb.BillingMode.PROVISIONED,  # Start with provisioned, can adjust later
                read_capacity=5,
                write_capacity=5,
                removal_policy=RemovalPolicy.RETAIN,
                time_to_live_attribute="ttl",  # ✅ Auto-expiry of old data
            )

            # ✅ Enable Auto-Scaling for Read/Write Capacity
            read_scaling = self.file_metadata_table.auto_scale_read_capacity(
                min_capacity=5, max_capacity=100
            )
            read_scaling.scale_on_utilization(target_utilization_percent=70)

            write_scaling = self.file_metadata_table.auto_scale_write_capacity(
                min_capacity=5, max_capacity=100
            )
            write_scaling.scale_on_utilization(target_utilization_percent=70)

            # ✅ GSI for Region-Based AI Queries
            self.file_metadata_table.add_global_secondary_index(
                index_name="RegionTierIndex",
                partition_key=dynamodb.Attribute(name="region_tier", type=dynamodb.AttributeType.STRING),
                sort_key=dynamodb.Attribute(name="upload_timestamp", type=dynamodb.AttributeType.NUMBER),
                projection_type=dynamodb.ProjectionType.ALL,
            )

            # ✅ LSI for Querying by File Type (E.g., Sales, Inventory, etc.)
            self.file_metadata_table.add_local_secondary_index(
                index_name="FileTypeIndex",
                sort_key=dynamodb.Attribute(name="file_type", type=dynamodb.AttributeType.STRING),
                projection_type=dynamodb.ProjectionType.ALL,
            )

            CfnOutput(self, "DynamoDBTableStatus", value=f"Created new table: {table_name}")

        # ✅ Attach IAM Policy for Lambda to Access DynamoDB
        self.file_metadata_table.grant_read_write_data(self.lambda_role)

        # ✅ Outputs
        CfnOutput(self, "BucketName", value=self.file_bucket.bucket_name)
        CfnOutput(self, "LambdaRoleArn", value=self.lambda_role.role_arn)
        CfnOutput(self, "FileMetadataTableName", value=self.file_metadata_table.table_name)