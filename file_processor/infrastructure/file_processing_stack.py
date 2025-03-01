from aws_cdk import (
    Stack,
    aws_ecr as ecr,
    aws_lambda as lambda_,
    aws_apigateway as apigw,
    aws_ec2 as ec2,
    aws_logs as logs,
    aws_s3 as s3,
    aws_sqs as sqs,
    aws_s3_notifications as s3n,
    aws_iam as iam,
    Duration,
    CfnOutput,
    Tags, RemovalPolicy, PhysicalName
)
from constructs import Construct
import uuid

class FileProcessingStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, vpc=None, lambda_role=None, sqs_queue_url=None, file_upload_bucket_name=None, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)
        # Environment variables
        project_name = self.node.try_get_context('project_name') or 'omni-insights'
        environment = self.node.try_get_context('environment') or 'dev'

        # Retrieve the ECR repository name, Lambda image name, and image tag from context
        ecr_repo_name = self.node.try_get_context('ecr_repo_name')
        lambda_image_name = self.node.try_get_context('lambda_image_name')
        image_tag = self.node.try_get_context('image_tag')

        if not ecr_repo_name or not lambda_image_name or not image_tag:
            raise ValueError("ECR repository name, Lambda image name, and image tag must be provided via context.")

        # Add stack tags for better resource management
        Tags.of(self).add('Project', project_name)
        Tags.of(self).add('Environment', environment)
        Tags.of(self).add('ManagedBy', 'CDK')
        Tags.of(self).add('ImageTag', image_tag)
        # Create VPC
        self.vpc = ec2.Vpc(
            self, "OmInsightsVpc",
            ip_addresses=ec2.IpAddresses.cidr("10.0.0.0/16"),  # Updated to use ipAddresses
            max_azs=2,
            subnet_configuration=[
                ec2.SubnetConfiguration(
                    name="public",
                    subnet_type=ec2.SubnetType.PUBLIC,
                    cidr_mask=24
                ),
                ec2.SubnetConfiguration(
                    name="private",
                    subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS,
                    cidr_mask=24
                )
            ],
            nat_gateways=1
        )

        # Create IAM Role for Lambda
        self.lambda_role = iam.Role(
            self, "LambdaExecutionRole",
            role_name=PhysicalName.GENERATE_IF_NEEDED,
            assumed_by=iam.ServicePrincipal("lambda.amazonaws.com"),
            managed_policies=[
                iam.ManagedPolicy.from_aws_managed_policy_name("service-role/AWSLambdaBasicExecutionRole"),
                iam.ManagedPolicy.from_aws_managed_policy_name("service-role/AWSLambdaVPCAccessExecutionRole")
            ]
        )

        # Add permissions for S3
        self.lambda_role.add_to_policy(
            iam.PolicyStatement(
                actions=[
                    "s3:GetObject",
                    "s3:PutObject",
                    "s3:ListBucket",
                    "s3:DeleteObject"
                ],
                resources=[
                    "arn:aws:s3:::*/*",
                    "arn:aws:s3:::*"
                ]
            )
        )

        # Add permissions for SQS
        self.lambda_role.add_to_policy(
            iam.PolicyStatement(
                actions=[
                    "sqs:SendMessage",
                    "sqs:ReceiveMessage",
                    "sqs:DeleteMessage",
                    "sqs:GetQueueAttributes",
                    "sqs:GetQueueUrl"
                ],
                resources=["arn:aws:sqs:*:*:*"]
            )
        )

        # Add permissions for DynamoDB
        self.lambda_role.add_to_policy(
            iam.PolicyStatement(
                actions=[
                    "dynamodb:GetItem",
                    "dynamodb:PutItem",
                    "dynamodb:UpdateItem",
                    "dynamodb:DeleteItem",
                    "dynamodb:Query",
                    "dynamodb:Scan",
                    "dynamodb:BatchGetItem",
                    "dynamodb:BatchWriteItem"
                ],
                resources=["arn:aws:dynamodb:*:*:table/*"]
            )
        )

        # Output VPC ID and Lambda Role ARN
        CfnOutput(self, "VpcId", value=self.vpc.vpc_id)
        CfnOutput(self, "LambdaRoleArn", value=self.lambda_role.role_arn)

        # Create SQS queue in this stack instead of referencing from another stack
        sqs_queue = sqs.Queue(
            self,
            "FileProcessingQueue",
            queue_name=f"{project_name}-file-processing-queue-{environment}",
            visibility_timeout=Duration.seconds(300),  # 5 minutes, matching Lambda timeout
            retention_period=Duration.days(14)
        )
        
        # Create S3 bucket in this stack instead of referencing from another stack
        file_bucket = s3.Bucket(
            self,
            "FileUploadBucket",
            bucket_name=f"{project_name}-file-uploads-{environment}-{str(uuid.uuid4())[:8]}".lower(),
            removal_policy=RemovalPolicy.RETAIN,
            auto_delete_objects=False,
            versioned=True,
            lifecycle_rules=[
                s3.LifecycleRule(
                    id="expire-old-versions",
                    enabled=True,
                    noncurrent_version_expiration=Duration.days(30)
                )
            ]
        )

        # Reference the existing ECR repository
        repository = ecr.Repository.from_repository_name(
            self, "OmInsightsBackendRepo",
            repository_name=ecr_repo_name
        )
        
        # Generate a short unique suffix for the function name
        # This ensures CloudFormation creates a new function rather than trying to update the existing one
        unique_id = str(uuid.uuid4())[:8]
        # Create the Lambda function
        self.file_processor_lambda = lambda_.DockerImageFunction(  # Change to DockerImageFunction
            self,
            "FileProcessorLambda",
            function_name=f"{project_name}-file-processing-{environment}-{unique_id}",
            code=lambda_.DockerImageCode.from_ecr(
                repository=repository,
                tag_or_digest=image_tag
            ),
            timeout=Duration.seconds(30),
            memory_size=256,
            vpc=vpc,
            vpc_subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS),
            role=lambda_role,
            log_retention=logs.RetentionDays.ONE_WEEK,
            environment={
                "ENVIRONMENT": environment,
                "PROJECT_NAME": project_name,
                "SQS_QUEUE_URL": sqs_queue.queue_url
            },
            retry_attempts=2  # Add retry policy for resilience
        )

        # Grant permissions to the Lambda function
        sqs_queue.grant_consume_messages(self.file_processor_lambda)
        file_bucket.grant_read_write(self.file_processor_lambda)

        # Create event source mapping to trigger Lambda from SQS
        lambda_.EventSourceMapping(
            self,
            "SqsEventSource",
            target=self.file_processor_lambda,
            event_source_arn=sqs_queue.queue_arn,
            batch_size=10,
            max_batching_window=Duration.seconds(30)
        )

        # Configure S3 to send notifications to SQS when files are uploaded
        file_bucket.add_event_notification(
            s3.EventType.OBJECT_CREATED,
            s3n.SqsDestination(sqs_queue)
        )

        # Outputs
        CfnOutput(self, "LambdaFunctionName", value=self.file_processor_lambda.function_name)
        CfnOutput(self, "FileUploadBucketName", value=file_bucket.bucket_name)
        CfnOutput(self, "SQSQueueUrl", value=sqs_queue.queue_url)

        # Add tags
        Tags.of(self).add("Project", project_name)
        Tags.of(self).add("Environment", environment)
        Tags.of(self).add("Module", "file_processor")