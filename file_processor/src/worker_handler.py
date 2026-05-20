"""Compatibility shim for the Worker Lambda handler."""

from file_processor.lambdas.worker.handler import lambda_handler

__all__ = ["lambda_handler"]
