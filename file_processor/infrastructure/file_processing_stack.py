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

class FileProcessingStack(Stack):
    """
    AWS CDK Stack for deploying file processing infrastructure.

    This stack creates a Lambda function that processes files from an S3 bucket
    based on messages received from an SQS queue. The Lambda function is deployed
    as a Docker container from an ECR repository.

    Parameters
    ----------
    scope : Construct
        The parent construct (usually an App or a Stage)
    construct_id : str
        The ID of the construct within the parent
    vpc : ec2.Vpc
        The VPC where the Lambda function will be deployed
    lambda_role : iam.Role
        The IAM role that the Lambda function will assume
    sqs_queue : sqs.Queue
        The SQS queue that will trigger the Lambda function
    file_bucket : s3.Bucket
        The S3 bucket where files will be stored and processed
    **kwargs
        Additional keyword arguments to pass to the parent Stack constructor

    Returns
    -------
    None

    Attributes
    ----------
    vpc : ec2.Vpc
        The VPC used by the stack
    lambda_role : iam.Role
        The IAM role used by the Lambda function
    sqs_queue : sqs.Queue
        The SQS queue used to trigger the Lambda function
    file_bucket : s3.Bucket
        The S3 bucket used for file storage
    file_processor_lambda : lambda_.DockerImageFunction
        The Lambda function that processes files
    """

    def __init__(self, scope: Construct, construct_id: str, vpc: ec2.Vpc, lambda_role: iam.Role, sqs_queue: sqs.Queue,
                 file_bucket: s3.Bucket, **kwargs) -> None:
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

        # ✅ Use a fixed function name instead of generating a new one each time
        lambda_function_name = f"{project_name}-file-processing-{environment}"

        # ✅ Create the Lambda function
        self.file_processor_lambda = lambda_.DockerImageFunction(
            self,
            "FileProcessorLambda",
            function_name=lambda_function_name,  # Use a fixed name
            code=lambda_.DockerImageCode.from_ecr(
                repository=repository,
                tag_or_digest=image_tag
            ),
            timeout=Duration.seconds(60),  # Increased timeout to handle large files
            memory_size=512,  # Increased memory for better performance
            vpc=self.vpc,
            vpc_subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS),
            role=self.lambda_role,
            log_retention=logs.RetentionDays.ONE_WEEK,
            environment={
                "SQS_QUEUE_URL": self.sqs_queue.queue_url,
                "S3_BUCKET_NAME": self.file_bucket.bucket_name
            },
            retry_attempts=2
        )

        # ✅ Grant necessary permissions to Lambda
        self.sqs_queue.grant_consume_messages(self.file_processor_lambda)
        self.file_bucket.grant_read_write(self.file_processor_lambda)

        # ✅ Attach IAM policy to allow Lambda to write logs
        self.file_processor_lambda.add_to_role_policy(
            iam.PolicyStatement(
                actions=["logs:CreateLogStream", "logs:PutLogEvents"],
                resources=["*"]
            )
        )

        # ✅ Create event source mapping for SQS
        lambda_.EventSourceMapping(
            self,
            "SqsEventSource",
            target=self.file_processor_lambda,
            event_source_arn=self.sqs_queue.queue_arn,
            batch_size=5,
            max_batching_window=Duration.seconds(120)  # Increased batching window for efficiency
        )

        # ✅ Outputs
        CfnOutput(self, "LambdaFunctionName", value=self.file_processor_lambda.function_name)
        CfnOutput(self, "FileUploadBucketName", value=self.file_bucket.bucket_name)
        CfnOutput(self, "SQSQueueUrl", value=self.sqs_queue.queue_url)