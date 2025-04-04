from aws_cdk import Stack, aws_lambda, Duration
from constructs import Construct

class ContextEngineStack(Stack):
    def __init__(self, scope: Construct, id: str, **kwargs):
        super().__init__(scope, id, **kwargs)
        aws_lambda.Function(
            self, "ContextEngineLambda",
            runtime=aws_lambda.Runtime.PYTHON_3_11,
            handler="src.handler.main",
            code=aws_lambda.Code.from_asset("."),
            timeout=Duration.seconds(30),
            memory_size=512
        )