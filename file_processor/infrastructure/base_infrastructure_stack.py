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

class BaseInfrastructureStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # ✅ Always Create a New VPC
        print("⚠️ Creating a new VPC instead of looking for an existing one.")
        self.vpc = ec2.Vpc(
            self,
            "OmInsightsVpc",
            max_azs=2,
            nat_gateways=1,
            subnet_configuration=[
                ec2.SubnetConfiguration(name="PublicSubnet", subnet_type=ec2.SubnetType.PUBLIC, cidr_mask=24),
                ec2.SubnetConfiguration(name="PrivateSubnet", subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS, cidr_mask=24),
            ]
        )
        print("✅ New VPC Created.")

        # ✅ IAM Role for Lambda
        self.lambda_role = iam.Role(
            self,
            "LambdaExecutionRole",
            assumed_by=iam.ServicePrincipal("lambda.amazonaws.com"),
            managed_policies=[
                iam.ManagedPolicy.from_aws_managed_policy_name("service-role/AWSLambdaBasicExecutionRole"),
                iam.ManagedPolicy.from_aws_managed_policy_name("service-role/AWSLambdaVPCAccessExecutionRole"),
            ]
        )

        # ✅ Ensure SQS Queue Exists
        queue_name = "omni-insights-file-processing-queue-dev"
        try:
            self.sqs_queue = sqs.Queue.from_queue_arn(
                self,
                "ExistingFileProcessingQueue",
                f"arn:aws:sqs:us-east-1:{self.account}:{queue_name}"
            )
            print("✅ Found existing SQS queue.")
        except Exception:
            print("⚠️ SQS queue not found. Creating a new one...")
            self.sqs_queue = sqs.Queue(
                self,
                "FileProcessingQueue",
                queue_name=queue_name,
                retention_period=Duration.days(4),
                visibility_timeout=Duration.seconds(60),
            )

        # ✅ Ensure S3 Bucket Exists
        bucket_name = "omni-insights-file-uploads-dev"
        try:
            self.file_bucket = s3.Bucket.from_bucket_name(self, "FileUploadBucket", bucket_name)
            print("✅ Found existing S3 bucket.")
        except Exception:
            print("⚠️ S3 bucket not found. Creating a new one...")
            self.file_bucket = s3.Bucket(
                self,
                "FileUploadBucket",
                bucket_name=bucket_name,
                removal_policy=RemovalPolicy.RETAIN,  # Prevents accidental deletion
                auto_delete_objects=False,
                versioned=True
            )

        # ✅ Allow S3 to send messages to SQS
        self.sqs_queue.add_to_resource_policy(
            iam.PolicyStatement(
                actions=["sqs:SendMessage"],
                effect=iam.Effect.ALLOW,
                principals=[iam.ServicePrincipal("s3.amazonaws.com")],
                resources=[self.sqs_queue.queue_arn],
                conditions={"ArnLike": {"aws:SourceArn": f"arn:aws:s3:::{bucket_name}"}}
            )
        )

        # ✅ Attach S3 event notification to SQS
        self.file_bucket.add_event_notification(
            s3.EventType.OBJECT_CREATED,
            s3n.SqsDestination(self.sqs_queue)
        )