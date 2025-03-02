from aws_cdk import (
    Stack,
    aws_ecr as ecr,
    aws_lambda as lambda_,
    aws_ec2 as ec2,
    aws_logs as logs,
    aws_iam as iam,
    aws_sqs as sqs,
    aws_s3 as s3,
    aws_dynamodb as dynamodb,
    Duration,
    CfnOutput,
    Tags, RemovalPolicy
)
from constructs import Construct

class FileProcessingStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, vpc: ec2.Vpc, lambda_role: iam.Role, sqs_queues: dict,
                 file_bucket: s3.Bucket, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        project_name = self.node.try_get_context('project_name') or 'omni-insights'
        environment = self.node.try_get_context('environment') or 'dev'

        # ✅ Reference ECR Repository
        ecr_repo_name = self.node.try_get_context('ecr_repo_name')
        image_tag = self.node.try_get_context('image_tag')

        if not ecr_repo_name or not image_tag:
            raise ValueError("ECR repository name and image tag must be provided via context.")

        # Reference the existing ECR repository
        repository = ecr.Repository.from_repository_name(
            self, "OmInsightsBackendRepo",
            repository_name=ecr_repo_name
        )
        # Add stack tags
        Tags.of(self).add('Project', project_name)
        Tags.of(self).add('Environment', environment)
        Tags.of(self).add('ManagedBy', 'CDK')
        Tags.of(self).add('Module', 'file_processor')
        Tags.of(self).add('ImageTag', image_tag)

        # ✅ Create a DynamoDB Table to Track Processing Status
        self.file_metadata_table = dynamodb.Table(
            self,
            "FileProcessingMetadata",
            partition_key=dynamodb.Attribute(name="file_name", type=dynamodb.AttributeType.STRING),
            removal_policy=RemovalPolicy.RETAIN
        )

        # ✅ Lambda Function for Processing Files
        self.file_processor_lambda = lambda_.DockerImageFunction(
            self,
            "FileProcessorLambda",
            function_name=f"{project_name}-file-processing-{environment}",
            code=lambda_.DockerImageCode.from_ecr(repository=repository, tag_or_digest=image_tag),
            timeout=Duration.seconds(90),
            memory_size=512,
            vpc=vpc,
            vpc_subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS),
            role=lambda_role,
            log_retention=logs.RetentionDays.ONE_WEEK,
            environment={
                "DYNAMODB_TABLE": self.file_metadata_table.table_name,
                "S3_BUCKET_NAME": file_bucket.bucket_name
            }
        )

        # ✅ Grant Permissions
        self.file_metadata_table.grant_write_data(self.file_processor_lambda)
        file_bucket.grant_read_write(self.file_processor_lambda)

        for queue in sqs_queues.values():
            queue.grant_consume_messages(self.file_processor_lambda)

            # ✅ Create event source mapping for SQS → Lambda
            lambda_.EventSourceMapping(
                self,
                f"{queue.node.id}-EventSource",
                target=self.file_processor_lambda,
                event_source_arn=queue.queue_arn,
                batch_size=5,
                max_batching_window=Duration.seconds(60)
            )

        # ✅ Outputs
        CfnOutput(self, "LambdaFunctionName", value=self.file_processor_lambda.function_name)
        CfnOutput(self, "FileUploadBucketName", value=file_bucket.bucket_name)