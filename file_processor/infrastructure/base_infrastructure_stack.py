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

class BaseInfrastructureStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # ✅ Create a VPC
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

        # ✅ Create the S3 Bucket
        bucket_name = "omni-insights-file-uploads-dev"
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

        # ✅ Create an SQS queue for each (region + subscription)
        for region in regions:
            for tier in subscription_tiers:
                queue_name = f"{region}-{tier}-file-processing-queue"

                # Create SQS Queue
                sqs_queue = sqs.Queue(
                    self,
                    queue_name,
                    queue_name=queue_name,
                    retention_period=Duration.days(4),
                    visibility_timeout=Duration.seconds(60)
                )
                self.sqs_queues[queue_name] = sqs_queue

                # ✅ Attach S3 Event Notifications to SQS Queue
                self.file_bucket.add_event_notification(
                    s3.EventType.OBJECT_CREATED,
                    s3n.SqsDestination(sqs_queue),
                    s3.NotificationKeyFilter(prefix=f"{region}/{tier}/")
                )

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

        # ✅ Create **DynamoDB Table** Here to Prevent Cyclic Dependency
        self.file_metadata_table = dynamodb.Table(
            self,
            "FileProcessingMetadata",
            partition_key=dynamodb.Attribute(name="file_name", type=dynamodb.AttributeType.STRING),
            removal_policy=RemovalPolicy.RETAIN
        )

        # ✅ Outputs
        CfnOutput(self, "BucketName", value=self.file_bucket.bucket_name)
        CfnOutput(self, "LambdaRoleArn", value=self.lambda_role.role_arn)