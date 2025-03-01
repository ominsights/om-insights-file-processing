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

class OmInsightsBackendStack(Stack):

    def __init__(self, scope: Construct, construct_id: str, vpc: ec2.IVpc, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # Use the VPC passed in
        self.vpc = vpc

        # Retrieve the project settings from context
        project_name = self.node.try_get_context('project_name') or 'omni-insights'
        environment = self.node.try_get_context('environment') or 'dev'
        aws_account = self.node.try_get_context('aws_account')
        aws_region = self.node.try_get_context('aws_region')
        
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

        # Create Lambda function with environment-specific name
        function_name = f"{project_name}-{lambda_image_name}-{environment}"
        
        # Configure Lambda log retention based on environment
        log_retention = logs.RetentionDays.ONE_WEEK
        if environment == 'prod':
            log_retention = logs.RetentionDays.ONE_MONTH
        elif environment == 'staging':
            log_retention = logs.RetentionDays.TWO_WEEKS
        
        # Configure Lambda scaling and timeout based on environment
        memory_size = 1024
        timeout_seconds = 30
        if environment == 'prod':
            memory_size = 2048
            timeout_seconds = 60
        
        lambda_function = lambda_.DockerImageFunction(
            self, "OmInsightsBackendFunction",
            function_name=function_name,  # Use environment-specific function name
            code=lambda_.DockerImageCode.from_ecr(
                repository=repository,
                tag=image_tag
            ),
            memory_size=memory_size,
            timeout=Duration.seconds(timeout_seconds),
            environment={
                "ENVIRONMENT": environment,
                "PROJECT_NAME": project_name,
                "VERSION": image_tag.split('-v')[1].split('-')[0] if '-v' in image_tag else 'unknown',
                "AWS_ACCOUNT_ID": aws_account or "",  # Use aws_account from context instead of os.environ
                "REGION_NAME": aws_region or "us-east-1"  # Provide a default region if aws_region is null
            },
            vpc=self.vpc,
            vpc_subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS),
            description=f"{project_name} backend function - {environment} - {image_tag}",
            log_retention=log_retention,
            tracing=lambda_.Tracing.ACTIVE  # Enable X-Ray tracing
        )

        # Create API Gateway with environment in name
        api_name = f"{project_name}-api-{environment}"
        
        # Configure throttling based on environment
        rate_limit = 10
        burst_limit = 20
        if environment == 'prod':
            rate_limit = 100
            burst_limit = 200
        elif environment == 'staging':
            rate_limit = 50
            burst_limit = 100
        
        api = apigw.LambdaRestApi(
            self, "OmInsightsBackendApi",
            rest_api_name=api_name,
            handler=lambda_function,
            proxy=False,  # We'll define specific routes
            deploy_options=apigw.StageOptions(
                stage_name="v1",
                throttling_rate_limit=rate_limit,
                throttling_burst_limit=burst_limit,
                description=f"API for {project_name} - {environment} environment",
                metrics_enabled=True,
                logging_level=apigw.MethodLoggingLevel.INFO,
                data_trace_enabled=environment != 'prod',  # Disable data tracing in prod for security
                tracing_enabled=True  # Enable X-Ray tracing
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

        # Add health check endpoint
        health = api.root.add_resource("health")
        health.add_method("GET")  # GET /health

        # Add version endpoint to expose deployment info
        version = api.root.add_resource("version")
        version.add_method("GET")  # GET /version

        # Add CloudWatch dashboard for monitoring
        if environment in ['staging', 'prod']:
            self.create_monitoring(lambda_function, api, function_name, environment)

        # Output the API URL
        CfnOutput(self, "ApiUrl",
                  value=api.url,
                  description=f"URL of the API Gateway ({environment})")

        # Output the ECR repository URI and name
        CfnOutput(self, "EcrRepositoryUri",
                  value=repository.repository_uri,
                  description="URI of the ECR repository")
        
        CfnOutput(self, "EcrRepositoryName",
                  value=repository.repository_name,
                  description="Name of the ECR repository")

        CfnOutput(self, "LambdaFunctionName",
                  value=lambda_function.function_name,
                  description=f"Name of the Lambda function ({environment})")
                  
        CfnOutput(self, "ImageTag",
                  value=image_tag,
                  description="Docker image tag used for this deployment")
                  
        CfnOutput(self, "Environment",
                  value=environment,
                  description="Deployment environment")

    def create_monitoring(self, lambda_function, api, function_name, environment):
        """Create CloudWatch dashboard and alarms for monitoring"""
        # This method would create CloudWatch dashboards and alarms
        # Implementation would depend on your specific monitoring needs
        pass