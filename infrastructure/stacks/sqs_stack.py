from aws_cdk import (
    Stack,
    aws_sqs as sqs,
    Duration,
    RemovalPolicy,
    CfnOutput,
)
from constructs import Construct

class SqsStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # Create a FIFO queue
        self.file_processing_queue = sqs.Queue(
            self, 
            "FileProcessingQueue",
            queue_name="file-processing-queue.fifo",
            fifo=True,
            content_based_deduplication=False,  # We'll generate our own deduplication IDs
            retention_period=Duration.days(4),
            visibility_timeout=Duration.minutes(5),
            removal_policy=RemovalPolicy.DESTROY
        )
        
        # Export the queue URL as a property and as a CloudFormation output
        CfnOutput(self, "FileProcessingQueueUrl", 
                 value=self.file_processing_queue.queue_url,
                 description="URL of the file processing queue")