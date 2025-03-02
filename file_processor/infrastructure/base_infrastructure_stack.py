from aws_cdk import (
    Stack,
    aws_ec2 as ec2,
    aws_sqs as sqs,
    aws_s3 as s3,
    aws_iam as iam,
    aws_s3_notifications as s3n,
    Duration,
    RemovalPolicy,
    CfnOutput
)
from constructs import Construct

class BaseInfrastructureStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # ✅ Always Create a New VPC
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

        # ✅ Create the S3 Bucket FIRST (before notifications)
        bucket_name = "omni-insights-file-uploads-dev"
        self.file_bucket = s3.Bucket(
            self,
            "FileUploadBucket",
            bucket_name=bucket_name,
            removal_policy=RemovalPolicy.RETAIN,  # Prevents accidental deletion
            auto_delete_objects=False,
            versioned=True
        )

        # ✅ Create SQS Queue SECOND (before attaching to S3)
        queue_name = "omni-insights-file-processing-queue-dev"
        self.sqs_queue = sqs.Queue(
            self,
            "FileProcessingQueue",
            queue_name=queue_name,
            retention_period=Duration.days(4),
            visibility_timeout=Duration.seconds(60),
        )

        # ✅ IAM Role for Lambda (independent of S3 & SQS)
        self.lambda_role = iam.Role(
            self,
            "LambdaExecutionRole",
            assumed_by=iam.ServicePrincipal("lambda.amazonaws.com"),
            managed_policies=[
                iam.ManagedPolicy.from_aws_managed_policy_name("service-role/AWSLambdaBasicExecutionRole"),
                iam.ManagedPolicy.from_aws_managed_policy_name("service-role/AWSLambdaVPCAccessExecutionRole"),
            ]
        )

        # ✅ Add IAM Policy AFTER S3 & SQS are Created
        self.lambda_role.add_to_policy(
            iam.PolicyStatement(
                actions=["s3:GetObject", "s3:PutObject"],
                resources=[self.file_bucket.bucket_arn + "/*"]
            )
        )

        # ✅ Allow S3 to Send Messages to SQS AFTER Everything Else
        self.sqs_queue.add_to_resource_policy(
            iam.PolicyStatement(
                actions=["sqs:SendMessage"],
                effect=iam.Effect.ALLOW,
                principals=[iam.ServicePrincipal("s3.amazonaws.com")],
                resources=[self.sqs_queue.queue_arn],
                conditions={"ArnLike": {"aws:SourceArn": self.file_bucket.bucket_arn}}
            )
        )

        # ✅ Attach S3 Event Notifications to SQS **After Ensuring All Resources Exist**
        notification = s3n.SqsDestination(self.sqs_queue)
        self.file_bucket.add_event_notification(s3.EventType.OBJECT_CREATED, notification)

        # ✅ Outputs for Reference
        CfnOutput(self, "BucketName", value=self.file_bucket.bucket_name)
        CfnOutput(self, "QueueName", value=self.sqs_queue.queue_name)
        CfnOutput(self, "LambdaRoleArn", value=self.lambda_role.role_arn)