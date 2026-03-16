# file_processor/ingestion/__init__.py
"""
Ingestion Domain - Router Lambda entry point.

Handles document ingestion requests from Business Service:
- Validates file type, size, business limits
- Checks for duplicates
- Routes valid requests to Worker Lambda

Components:
- handler.py: Lambda handler
- gate.py: DocumentGate (validation logic)
"""

from file_processor.ingestion.gate import DocumentGate

__all__=["DocumentGate"]