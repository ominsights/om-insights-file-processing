# file_processor/di/__init__.py
"""
Dependency Injection Containers for File Processing.

Two containers for two Lambda entry points:
- RouterContainer: Lightweight, for gate validation only
- WorkerContainer: Heavy, for full processing pipeline
"""
from file_processor.di.router_container import RouterContainer
from file_processor.di.worker_container import WorkerContainer

__all__=["RouterContainer", "WorkerContainer", ]