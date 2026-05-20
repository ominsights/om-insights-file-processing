"""Reindex Lambda entry point.

Today reindex uses the Worker handler contract. This shim gives the Lambda its
own import path now, so a future reindex-specific service can split without
changing the CDK resource identity again.
"""

from file_processor.lambdas.worker.handler import lambda_handler

__all__ = ["lambda_handler"]
