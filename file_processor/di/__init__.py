# file_processor/di/__init__.py
"""
Compatibility exports for File Processing containers.

Active Lambda composition roots live under file_processor/lambdas/.
"""
from file_processor.di.router_container import RouterContainer
from file_processor.di.worker_container import WorkerContainer

__all__=["RouterContainer", "WorkerContainer", ]
