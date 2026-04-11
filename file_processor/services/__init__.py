# file_processor/services/__init__.py
"""
Service Layer — Business logic for Lambda handlers.

Follows Thin Handler / Fat Service pattern:
  Handler (AWS wiring) → Service (business logic) → Pipeline/Repository (data access)

Services:
  - RouterService: Gate validation + SQS forwarding
  - WorkerService: SQS parsing, validation, pipeline delegation, error classification
"""

from file_processor.services.router_service import RouterService
from file_processor.services.worker_service import WorkerService

__all__=["RouterService", "WorkerService"]