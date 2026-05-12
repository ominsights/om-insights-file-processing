import os
from pathlib import Path

from aws_cdk import (
    DockerBuildSecret,
    Duration,
    Fn,
    Stack,
    aws_ec2 as ec2,
    aws_iam as iam,
    aws_lambda as _lambda,
    aws_lambda_event_sources as eventsources,
    aws_sqs as sqs,
    aws_ssm as ssm,
)
from constructs import Construct

SHARED_LAYER_VERSION = "0.6.2"


class FileProcessingStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, **kwargs):
        super().__init__(scope, construct_id, **kwargs)

        repo_root = Path(__file__).resolve().parents[2]
        workspace_root = repo_root.parent  # Om_Projects/
        shared_build_secret = os.environ.get("PIP_INDEX_URL_SECRET_FILE")
        docker_asset_defaults = {
            "build_args": {
                "OMINSIGHTS_SHARED_VERSION": os.environ.get(
                    "OMINSIGHTS_SHARED_VERSION", SHARED_LAYER_VERSION
                ),
            },
        }
        if shared_build_secret:
            docker_asset_defaults["build_secrets"] = {
                "pip_index_url": DockerBuildSecret.from_src(shared_build_secret),
            }

        vpc_id = ssm.StringParameter.value_for_string_parameter(self, "/ominsights/prod/infra/vpc-id")
        private_subnet_ids = Fn.split(
            ",",
            ssm.StringParameter.value_for_string_parameter(self, "/ominsights/prod/infra/private-subnet-ids"),
        )
        lambda_sg_id = ssm.StringParameter.value_for_string_parameter(self, "/ominsights/prod/infra/lambda-sg-id")
        input_queue_url = ssm.StringParameter.value_for_string_parameter(self, "/ominsights/prod/infra/input-queue-url")
        input_queue_arn = ssm.StringParameter.value_for_string_parameter(self, "/ominsights/prod/infra/input-queue-arn")
        worker_queue_url = ssm.StringParameter.value_for_string_parameter(self, "/ominsights/prod/infra/worker-queue-url")
        worker_queue_arn = ssm.StringParameter.value_for_string_parameter(self, "/ominsights/prod/infra/worker-queue-arn")
        documents_bucket = ssm.StringParameter.value_for_string_parameter(
            self, "/ominsights/prod/infra/documents-bucket-name"
        )
        embedding_model = ssm.StringParameter.value_for_string_parameter(
            self, "/ominsights/prod/file-processing/embedding-model-id"
        )
        embedding_dimensions = ssm.StringParameter.value_for_string_parameter(
            self, "/ominsights/prod/file-processing/embedding-dimensions"
        )

        vpc = ec2.Vpc.from_vpc_attributes(
            self,
            "Vpc",
            vpc_id=vpc_id,
            availability_zones=Fn.get_azs(),
            private_subnet_ids=private_subnet_ids,
        )
        lambda_sg = ec2.SecurityGroup.from_security_group_id(self, "LambdaSecurityGroup", lambda_sg_id)

        input_queue = sqs.Queue.from_queue_arn(
            self,
            "InputQueue",
            input_queue_arn,
        )
        worker_queue = sqs.Queue.from_queue_arn(
            self,
            "WorkerQueue",
            worker_queue_arn,
        )

        common_env = {
            "ENVIRONMENT": "prod",
            "MONGODB_DATABASE": "business-service",
            "MONGODB_SECRET_NAME": "ominsights/prod/mongodb-uri",
            "S3_DOCUMENTS_BUCKET": documents_bucket,
            # Prod is Bedrock-first before the first real corpus so OmInsights
            # avoids an OpenAI->Bedrock reindex of confidential legal data.
            "EMBEDDING_PROVIDER": "bedrock",
            "REQUIRED_EMBEDDING_PROVIDER": "bedrock",
            "REQUIRED_EMBEDDING_MODEL": embedding_model,
            "REQUIRED_EMBEDDING_DIMENSIONS": embedding_dimensions,
            "OPENAI_EMBEDDING_MODEL": "text-embedding-3-small",
            "EMBEDDING_DIMENSIONS": embedding_dimensions,
            "EMBEDDING_TIMEOUT_SECONDS": "60",
            "OPENAI_API_KEY_SECRET_NAME": "ominsights/prod/openai-api-key",
            # Secure prod default: do not let a LlamaParse secret's presence decide
            # whether real legal documents leave the AWS boundary.
            "PARSER_PROVIDER": "basic_text",
            "ALLOWED_PARSER_PROVIDERS": "basic_text",
            "LLAMAPARSE_TIMEOUT_SECONDS": "240",
            "BEDROCK_MODEL_ID": embedding_model,
            "BEDROCK_DIMENSIONS": embedding_dimensions,
        }

        lambda_s3_readwrite = iam.PolicyStatement(
            actions=[
                "s3:GetObject",
                "s3:PutObject",
                "s3:DeleteObject",
                "s3:DeleteObjectVersion",
                "s3:ListBucket",
                "s3:ListBucketVersions",
            ],
            resources=["*"],
        )
        lambda_secrets_read = iam.PolicyStatement(
            actions=["secretsmanager:GetSecretValue"],
            resources=["*"],
        )

        # Use Docker-based Lambda images — bypass 250MB unzipped zip limit
        self.router_lambda = _lambda.DockerImageFunction(
            self,
            "RouterLambda",
            code=_lambda.DockerImageCode.from_image_asset(
                str(workspace_root),
                file="om-insights-file-processing/Dockerfile",
                cmd=["file_processor.src.router_handler.lambda_handler"],
                **docker_asset_defaults,
            ),
            memory_size=256,
            timeout=Duration.seconds(30),
            vpc=vpc,
            vpc_subnets=ec2.SubnetSelection(subnets=vpc.private_subnets),
            security_groups=[lambda_sg],
            environment={**common_env, "WORKER_QUEUE_URL": worker_queue_url},
        )
        self.router_lambda.add_to_role_policy(lambda_s3_readwrite)
        self.router_lambda.add_to_role_policy(lambda_secrets_read)
        self.router_lambda.add_event_source(
            eventsources.SqsEventSource(
                input_queue,
                batch_size=10,
                max_concurrency=10,
            )
        )
        worker_queue.grant_send_messages(self.router_lambda)

        self.worker_lambda = _lambda.DockerImageFunction(
            self,
            "WorkerLambda",
            code=_lambda.DockerImageCode.from_image_asset(
                str(workspace_root),
                file="om-insights-file-processing/Dockerfile",
                cmd=["file_processor.src.worker_handler.lambda_handler"],
                **docker_asset_defaults,
            ),
            memory_size=1024,
            # Large legal uploads can spend several minutes in provider retries
            # and MongoDB chunk writes. The shared worker queue visibility is
            # 30 minutes, so a 15-minute worker timeout avoids false DLQ moves
            # without changing the shell pipeline.
            timeout=Duration.seconds(900),
            vpc=vpc,
            vpc_subnets=ec2.SubnetSelection(subnets=vpc.private_subnets),
            security_groups=[lambda_sg],
            environment=common_env,
        )
        self.worker_lambda.add_to_role_policy(lambda_s3_readwrite)
        self.worker_lambda.add_to_role_policy(lambda_secrets_read)
        self.worker_lambda.add_to_role_policy(
            iam.PolicyStatement(
                actions=["bedrock:InvokeModel"],
                resources=["*"],
            )
        )
        self.worker_lambda.add_event_source(
            eventsources.SqsEventSource(
                worker_queue,
                batch_size=1,
                max_concurrency=5,
            )
        )

        self.reindex_lambda = _lambda.DockerImageFunction(
            self,
            "ReindexLambda",
            code=_lambda.DockerImageCode.from_image_asset(
                str(workspace_root),
                file="om-insights-file-processing/Dockerfile",
                cmd=["file_processor.src.worker_handler.lambda_handler"],
                **docker_asset_defaults,
            ),
            memory_size=1024,
            timeout=Duration.seconds(900),
            vpc=vpc,
            vpc_subnets=ec2.SubnetSelection(subnets=vpc.private_subnets),
            security_groups=[lambda_sg],
            environment=common_env,
        )
        self.reindex_lambda.add_to_role_policy(lambda_s3_readwrite)
        self.reindex_lambda.add_to_role_policy(lambda_secrets_read)
        self.reindex_lambda.add_to_role_policy(
            iam.PolicyStatement(
                actions=["bedrock:InvokeModel"],
                resources=["*"],
            )
        )
