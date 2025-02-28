from aws_cdk import (
    Stack,
    aws_ecr as ecr,
    aws_lambda as lambda_,
    aws_apigateway as apigw,
    aws_ec2 as ec2,
    Duration,
    RemovalPolicy,
    CfnOutput
)
from constructs import Construct

class OmInsightsBackendStack(Stack):

    def __init__(self, scope: Construct, construct_id: str, vpc: ec2.IVpc, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # Use the VPC passed in
        self.vpc = vpc

        # Retrieve the ECR repository name, Lambda image name, and image tag from context
        ecr_repo_name = self.node.try_get_context('ecr_repo_name')
        lambda_image_name = self.node.try_get_context('lambda_image_name')
        image_tag = self.node.try_get_context('image_tag')

        if not ecr_repo_name or not lambda_image_name or not image_tag:
            raise ValueError("ECR repository name, Lambda image name, and image tag must be provided via context.")

        # Reference the existing ECR repository
        repository = ecr.Repository.from_repository_name(
            self, "OmInsightsBackendRepo",
            repository_name=ecr_repo_name
        )

        # Create Lambda function
        lambda_function = lambda_.DockerImageFunction(
            self, "OmInsightsBackendFunction",
            function_name=lambda_image_name,  # Use the Lambda image name as the function name
            code=lambda_.DockerImageCode.from_ecr(
                repository=repository,
                tag=image_tag
            ),
            memory_size=1024,
            timeout=Duration.seconds(30),
            environment={
                "ENVIRONMENT": self.node.try_get_context('environment') or 'dev'
            },
            vpc=self.vpc,
            vpc_subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS)
        )

        # Create API Gateway
        api = apigw.LambdaRestApi(
            self, "OmInsightsBackendApi",
            handler=lambda_function,
            proxy=False,  # We'll define specific routes
            deploy_options=apigw.StageOptions(
                stage_name="v1",
                throttling_rate_limit=10,
                throttling_burst_limit=20
            )
        )

        # Define API routes
        items = api.root.add_resource("items")
        items.add_method("GET")  # GET /items
        items.add_method("POST")  # POST /items

        item = items.add_resource("{item_id}")
        item.add_method("GET")  # GET /items/{item_id}
        item.add_method("PUT")  # PUT /items/{item_id}
        item.add_method("DELETE")  # DELETE /items/{item_id}

        # Output the API URL
        CfnOutput(self, "ApiUrl",
                  value=api.url,
                  description="URL of the API Gateway")

        # Output the ECR repository URI and name
        CfnOutput(self, "EcrRepositoryUri",
                  value=repository.repository_uri,
                  description="URI of the ECR repository")
        
        CfnOutput(self, "EcrRepositoryName",
                  value=repository.repository_name,
                  description="Name of the ECR repository")

        CfnOutput(self, "LambdaFunctionName",
                  value=lambda_function.function_name,
                  description="Name of the Lambda function")