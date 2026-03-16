# file_processor/src/__init__.py
"""
Lambda Handlers — Single entry points for each Lambda function.

All Lambda entry points live here (Lesson 1: single entry point per service).
Business logic stays in processing/, ingestion/, etc.

Handlers:
  - router_handler.py: Gate validation → forward to Worker queue
  - worker_handler.py: Parse → Chunk → Embed → Store pipeline
"""
