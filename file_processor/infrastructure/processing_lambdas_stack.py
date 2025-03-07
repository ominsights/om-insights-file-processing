import os
import yaml
from aws_cdk import (
    Stack,
    aws_lambda as lambda_,
    aws_logs as logs,
    aws_iam as iam,
    aws_ssm as ssm,
    aws_sqs as sqs,
    Duration
)
from aws_cdk.aws_lambda import IFunction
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

        # ✅ Create Lambda functions
        for key, lambda_config in config["lambda_functions"].items():
            function_name = f"{project_name}-{lambda_config['function_name_suffix']}-{environment}"
            # ✅ Create Lambda function
            lambda_function = lambda_.DockerImageFunction(
                self,
                f"{key.capitalize()}ProcessingLambda",
                function_name=function_name,
                code=lambda_.DockerImageCode.from_ecr(repository=repository, tag_or_digest=image_tag),
                timeout=Duration.seconds(lambda_config["timeout"]),
                memory_size=lambda_config["memory"],
                role=lambda_role,
                log_retention=logs.RetentionDays.ONE_WEEK,
                environment=lambda_config["env_vars"]
            )

            # ✅ Get the respective SQS queue
            queue_name = lambda_config.get("sqs_queue_name")
            if queue_name:
                queue = sqs_queues.get(queue_name)
                if queue:
                    # ✅ Grant Lambda permissions to consume messages from its SQS queue
                    queue.grant_consume_messages(lambda_function)
                    # Cast lambda_function to IFunction

                    lambda_function_interface: IFunction = lambda_function

                    # ✅ Attach the SQS queue as an Event Source for the Lambda
                    lambda_.EventSourceMapping(
                        self,
                        f"{key.capitalize()}SQSTrigger",
                        target=lambda_function_interface,
                        event_source_arn=queue.queue_arn,
                        batch_size=5,
                        max_batching_window=Duration.seconds(30)
                    )

            # ✅ Save Lambda function name in SSM Parameter Store
            ssm.StringParameter(
                self,
                f"{key.capitalize()}LambdaSSM",
                parameter_name=f"{config['ssm_parameter_prefix']}/{key}-processing",
                string_value=lambda_function.function_name
            )