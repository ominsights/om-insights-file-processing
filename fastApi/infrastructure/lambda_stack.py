from aws_cdk import (
    Stack,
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

class FastApiLambdaStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, vpc, lambda_role, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # Environment variables
        environment = self.node.try_get_context('environment') or 'dev'
        project_name = self.node.try_get_context('project_name') or 'omni-insights'
        
        # Create the Lambda function
        self.lambda_function = lambda_.Function(
            self, "FastApiLambdaFunction",
            function_name=f"{project_name}-fastapi-geo_region_lambda-{environment}",
            runtime=lambda_.Runtime.PYTHON_3_9,
            handler="lambda_test_fastApi_ASGI.src.geo_region_lambda.main.lambda_handler",
            code=lambda_.Code.from_asset("../../lambda_test_fastApi_ASGI/"),  # Include the whole module
            timeout=Duration.seconds(30),
            memory_size=512,  # FastAPI might need more memory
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
            self, "FastApiLambdaApi",
            rest_api_name=f"{project_name}-fastapi-geo_region_lambda-api-{environment}",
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
        Tags.of(self).add("Module", "lambda_test_fastApi_ASGI")