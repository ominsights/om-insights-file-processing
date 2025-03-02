from aws_cdk import (
    Stack,
    aws_ec2 as ec2,
    aws_sqs as sqs,
    aws_s3 as s3,
    aws_iam as iam,
    aws_s3_notifications as s3n,
    Duration,
    RemovalPolicy
)
from constructs import Construct
import uuid

class BaseInfrastructureStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # ✅ VPC with Public and Private Subnets
        self.vpc = ec2.Vpc(
            self,
            "OmInsightsVpc",
            max_azs=2,
            nat_gateways=1,
            subnet_configuration=[
                ec2.SubnetConfiguration(
                    name="PublicSubnet",
                    subnet_type=ec2.SubnetType.PUBLIC,
                    cidr_mask=24
                ),
                ec2.SubnetConfiguration(
                    name="PrivateSubnet",
                    subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS,
                    cidr_mask=24
                )
            ]
        )

        # ✅ IAM Role for Lambda
        self.lambda_role = iam.Role(
            self,
            "LambdaExecutionRole",
            assumed_by=iam.ServicePrincipal("lambda.amazonaws.com"),
            managed_policies=[
                iam.ManagedPolicy.from_aws_managed_policy_name("service-role/AWSLambdaBasicExecutionRole"),
                iam.ManagedPolicy.from_aws_managed_policy_name("service-role/AWSLambdaVPCAccessExecutionRole")
            ]
        )

        # ✅ Ensure SQS queue is properly created
        self.sqs_queue = sqs.Queue(
            self,
            "FileProcessingQueue",
            queue_name="omni-insights-file-processing-queue-dev",
            visibility_timeout=Duration.seconds(300),
            retention_period=Duration.days(14)
        )

        # ✅ Ensure S3 Bucket is properly created
        self.file_bucket = s3.Bucket(
            self,
            "FileUploadBucket",
            bucket_name=f"omni-insights-file-uploads-{str(uuid.uuid4())[:8]}".lower(),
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
        # ✅ Fix: Explicitly use SQS queue ARN instead of manually referencing URLs
        self.sqs_queue.grant_send_messages(self.lambda_role)

        # **Configure S3 to send event notifications to SQS**
        self.file_bucket.add_event_notification(
            s3.EventType.OBJECT_CREATED,
            s3n.SqsDestination(self.sqs_queue)
        )