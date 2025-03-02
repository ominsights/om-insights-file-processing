from aws_cdk import (
    Stack,
    aws_ecr as ecr,
    aws_lambda as lambda_,
    aws_ec2 as ec2,
    aws_logs as logs,
    aws_iam as iam,
    aws_sqs as sqs,
    aws_s3 as s3,
    Duration,
    CfnOutput,
    Tags
)
from constructs import Construct
import uuid

class FileProcessingStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, vpc: ec2.Vpc, lambda_role: iam.Role, sqs_queue: sqs.Queue, file_bucket: s3.Bucket, **kwargs) -> None:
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

        # Add stack tags
        Tags.of(self).add('Project', project_name)
        Tags.of(self).add('Environment', environment)
        Tags.of(self).add('ManagedBy', 'CDK')
        Tags.of(self).add('Module', 'file_processor')
        Tags.of(self).add('ImageTag', image_tag)

        # Use the VPC, Lambda role, SQS queue, and S3 bucket passed from the base infrastructure stack
        self.vpc = vpc
        self.lambda_role = lambda_role
        self.sqs_queue = sqs_queue
        self.file_bucket = file_bucket

        # Reference the existing ECR repository
        repository = ecr.Repository.from_repository_name(
            self, "OmInsightsBackendRepo",
            repository_name=ecr_repo_name
        )

        # Generate a short unique suffix for the function name
        unique_id = str(uuid.uuid4())[:8]

        # Create the Lambda function
        self.file_processor_lambda = lambda_.DockerImageFunction(
            self,
            "FileProcessorLambda",
            function_name=f"{project_name}-file-processing-{environment}-{unique_id}",
            code=lambda_.DockerImageCode.from_ecr(
                repository=repository,
                tag_or_digest=image_tag
            ),
            timeout=Duration.seconds(30),
            memory_size=256,
            vpc=self.vpc,
            vpc_subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS),
            role=self.lambda_role,
            log_retention=logs.RetentionDays.ONE_WEEK,
            environment={
                "SQS_QUEUE_URL": self.sqs_queue.queue_url
            },
            retry_attempts=2
        )

        # Grant permissions
        self.sqs_queue.grant_consume_messages(self.file_processor_lambda)
        self.file_bucket.grant_read_write(self.file_processor_lambda)

        # Create event source mapping for SQS
        lambda_.EventSourceMapping(
            self,
            "SqsEventSource",
            target=self.file_processor_lambda,
            event_source_arn=self.sqs_queue.queue_arn,
            batch_size=10,
            max_batching_window=Duration.seconds(30)
        )

        # Outputs
        CfnOutput(self, "LambdaFunctionName", value=self.file_processor_lambda.function_name)
        CfnOutput(self, "FileUploadBucketName", value=self.file_bucket.bucket_name)
        CfnOutput(self, "SQSQueueUrl", value=self.sqs_queue.queue_url)