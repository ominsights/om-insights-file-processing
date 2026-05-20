"""Compatibility shim for the Router Lambda handler."""

from file_processor.lambdas.router.handler import lambda_handler

__all__ = ["lambda_handler"]
