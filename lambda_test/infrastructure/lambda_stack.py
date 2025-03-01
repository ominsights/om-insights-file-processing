from aws_cdk import (
    Stack,
    aws_ecr as ecr,
    aws_lambda as lambda_,
    aws_apigateway as apigw,
    aws_ec2 as ec2,
    aws_logs as logs,
    aws_iam as iam,
    Duration,
    CfnOutput,
    Tags
)
from constructs import Construct
import uuid

class LambdaTestStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, vpc, lambda_role, **kwargs) -> None:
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

        # Add stack tags for better resource management
        Tags.of(self).add('Project', project_name)
        Tags.of(self).add('Environment', environment)
        Tags.of(self).add('ManagedBy', 'CDK')
        Tags.of(self).add('ImageTag', image_tag)

        # Reference the existing ECR repository
        repository = ecr.Repository.from_repository_name(
            self, "OmInsightsBackendRepo",
            repository_name=ecr_repo_name
        )
        
        # Generate a short unique suffix for the function name
        # This ensures CloudFormation creates a new function rather than trying to update the existing one
        unique_id = str(uuid.uuid4())[:8]
        
        # Create the Lambda function using DockerImageFunction
        self.lambda_function = lambda_.DockerImageFunction(
            self, "LambdaTestFunction",
            function_name=f"{project_name}-lambda-test-{environment}-{unique_id}",
            code=lambda_.DockerImageCode.from_ecr(
                repository=repository,
                tag_or_digest=image_tag
            ),
            timeout=Duration.seconds(30),
            memory_size=256,
            vpc=vpc,
            vpc_subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS),
            role=lambda_role,
            log_retention=logs.RetentionDays.ONE_WEEK,
            environment={
                "ENVIRONMENT": environment,
                "PROJECT_NAME": project_name
            }
        )
        
        # Create API Gateway
        api = apigw.LambdaRestApi(
            self, "LambdaTestApi",
            rest_api_name=f"{project_name}-lambda-test-api-{environment}",
            handler=self.lambda_function,
            proxy=True,
            deploy_options=apigw.StageOptions(
                stage_name="v1",
                logging_level=apigw.MethodLoggingLevel.INFO
            )
        )
        
        # Output the API URL
        CfnOutput(self, "ApiUrl", value=api.url)
        CfnOutput(self, "LambdaFunctionName", value=self.lambda_function.function_name)
        
        # Add tags
        Tags.of(self).add("Project", project_name)
        Tags.of(self).add("Environment", environment)
        Tags.of(self).add("Module", "lambda_test")