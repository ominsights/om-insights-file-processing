from aws_cdk import (
    Stack,
    aws_s3 as s3,
    RemovalPolicy,
    Duration,
    CfnOutput,
)
from constructs import Construct


class S3Stack(Stack):
    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # Create an S3 bucket for file uploads
        self.file_upload_bucket = s3.Bucket(
            self,
            "FileUploadBucket",
            bucket_name="om-insights-file-uploads",  # Consider adding environment suffix in production
            removal_policy=RemovalPolicy.RETAIN,
            cors=[
                s3.CorsRule(
                    allowed_methods=[s3.HttpMethods.PUT, s3.HttpMethods.POST, s3.HttpMethods.GET],
                    allowed_origins=["*"],  # In production, restrict this to your frontend domain
                    allowed_headers=["*"],
                    max_age=3000
                )
            ],
            lifecycle_rules=[
                s3.LifecycleRule(
                    id="archive-old-files",
                    enabled=True,
                    transitions=[
                        s3.Transition(
                            storage_class=s3.StorageClass.INTELLIGENT_TIERING,
                            transition_after=Duration.days(30)
                        )
                    ]
                )
            ],
            versioned=True,  # Enable versioning for data protection
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL  # Security best practice
        )

        # Export the bucket name and ARN as CloudFormation outputs
        CfnOutput(
            self, 
            "FileUploadBucketName",
            value=self.file_upload_bucket.bucket_name,
            description="Name of the file upload bucket"
        )
        
        CfnOutput(
            self, 
            "FileUploadBucketArn",
            value=self.file_upload_bucket.bucket_arn,
            description="ARN of the file upload bucket"
        )