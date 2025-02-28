#!/usr/bin/env python3
import os
from aws_cdk import (
    Stack,
    aws_lambda as lambda_,
    aws_apigateway as apigw,
    aws_ecr as ecr,
    Duration,
    App
)
from constructs import Construct

class OmInsightsBackendStack(Stack):

    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # Reference existing ECR repository
        repository = ecr.Repository.from_repository_name(
            self, "OmInsightsBackendRepo",
            repository_name="lambda-container"
        )

        # Create Lambda function
        lambda_function = lambda_.DockerImageFunction(
            self, "OmInsightsBackendFunction",
            code=lambda_.DockerImageCode.from_ecr(
                repository=repository,
                tag="latest-docker"  # Use 'latest' tag or specify a version
            ),
            memory_size=1024,
            timeout=Duration.seconds(30),
            environment={
                "ENVIRONMENT": os.environ.get("ENVIRONMENT", "dev")
            }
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

app = App()
OmInsightsBackendStack(app, "OmInsightsBackendStack")
app.synth()