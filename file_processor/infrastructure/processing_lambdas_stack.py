import os

import yaml
from aws_cdk import (
    Stack,
    aws_lambda as lambda_,
    aws_logs as logs,
    aws_iam as iam,
    Duration
)
from aws_cdk.aws_lambda_event_sources import SqsEventSource
from constructs import Construct


class ProcessingLambdasStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, lambda_role: iam.Role, repository, image_tag: str, sqs_queues: dict, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)
        # Load configuration
        config_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'config', 'lambda_config.yaml')
        with open(config_path, 'r') as config_file:
            config = yaml.safe_load(config_file)

        project_name = self.node.try_get_context('project_name') or config['project_name']
        environment = self.node.try_get_context('environment') or config['default_environment']

        # ✅ Create Lambda functions dynamically
        for key, lambda_config in config["lambda_functions"].items():
            # ✅ Get handler from config
            handler = lambda_config.get("handler")
            if not handler:
                raise ValueError(f"No handler defined for Lambda '{key}' in config")
            handler_cmd = [handler]
            lambda_function = lambda_.DockerImageFunction(
                self,
                f"{key.capitalize()}ProcessingLambda",
                function_name=f"{project_name}-{lambda_config['function_name_suffix']}-{environment}",
                code=lambda_.DockerImageCode.from_ecr(
                    repository=repository,
                    tag_or_digest=image_tag,
                    cmd=handler_cmd  # ✅ Dynamically set CMD handler here
                ),
                timeout=Duration.seconds(lambda_config.get("timeout", 60)),
                memory_size=lambda_config.get("memory", 1024),
                role=lambda_role,
                log_retention=logs.RetentionDays.ONE_WEEK,
                environment=lambda_config["env_vars"]
            )

            queue_key = key  # direct and clear
            if queue_key in sqs_queues:
                queue = sqs_queues[queue_key]
                queue.grant_consume_messages(lambda_function)
                lambda_function.add_event_source(SqsEventSource(
                    queue,
                    batch_size=5,
                    max_batching_window=Duration.seconds(30)
                ))
            else:
                raise ValueError(f"SQS queue '{key}' not found in provided queues dict.")