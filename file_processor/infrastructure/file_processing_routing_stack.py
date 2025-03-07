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
    Tags
)
from constructs import Construct

class FileProcessingStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, vpc: ec2.Vpc, lambda_role: iam.Role, sqs_queues: dict,
                 file_bucket: s3.Bucket, file_metadata_table: dynamodb.Table, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        project_name = self.node.try_get_context('project_name') or 'om-insights'
        environment = self.node.try_get_context('environment') or 'dev'

        # ✅ Reference ECR Repository
        ecr_repo_name = self.node.try_get_context('ecr_repo_name')
        image_tag = self.node.try_get_context('image_tag')

        if not ecr_repo_name or not image_tag:
            raise ValueError("ECR repository name and image tag must be provided via context.")

        # **🔹 FIX: Store the repository as an instance variable**
        self.repository = ecr.Repository.from_repository_name(
            self, "OmInsightsBackendRepo",
            repository_name=ecr_repo_name
        )

        # ✅ Create Worker SQS Queues (Sales, Inventory, etc.)
        self.worker_queues = {
            "sales": sqs.Queue(self, "SalesQueue",
                               queue_name=f"{project_name}-sales-queue-{environment}",
                               visibility_timeout=Duration.seconds(60)),
            "inventory": sqs.Queue(self, "InventoryQueue",
                                   queue_name=f"{project_name}-inventory-queue-{environment}",
                                   visibility_timeout=Duration.seconds(60))
        }

        # ✅ Routing Lambda
        self.routing_lambda = lambda_.DockerImageFunction(
            self,
            "RoutingLambda",
            function_name=f"{project_name}-routing-{environment}",
            code=lambda_.DockerImageCode.from_ecr(repository=self.repository, tag_or_digest=image_tag),
            timeout=Duration.seconds(30),
            memory_size=512,
            vpc=vpc,
            vpc_subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS),
            role=lambda_role,
            log_retention=logs.RetentionDays.ONE_WEEK,
            environment={
                "DYNAMODB_TABLE": file_metadata_table.table_name,
                "S3_BUCKET_NAME": file_bucket.bucket_name,
                "SALES_QUEUE_URL": self.worker_queues["sales"].queue_url,
                "INVENTORY_QUEUE_URL": self.worker_queues["inventory"].queue_url,
                "LOG_LEVEL": "DEBUG"
            }
        )

        # ✅ Grant Permissions
        file_metadata_table.grant_write_data(self.routing_lambda)
        file_bucket.grant_read_write(self.routing_lambda)

        for queue in self.worker_queues.values():
            queue.grant_send_messages(self.routing_lambda)

        for queue in sqs_queues.values():
            queue.grant_consume_messages(self.routing_lambda)

            # ✅ Attach SQS as an Event Source for Lambda
            lambda_.EventSourceMapping(
                self,
                f"{queue.node.id}-EventSource",
                target=self.routing_lambda,
                event_source_arn=queue.queue_arn,
                batch_size=5,
                max_batching_window=Duration.seconds(30)
            )

        # ✅ Outputs
        CfnOutput(self, "SalesQueueUrl", value=self.worker_queues["sales"].queue_url)
        CfnOutput(self, "InventoryQueueUrl", value=self.worker_queues["inventory"].queue_url)