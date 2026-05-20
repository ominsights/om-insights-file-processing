# file_processor/ingestion/__init__.py
"""
Ingestion Domain - Gate validation logic.

Handles document ingestion validation from Business Service:
- Validates file type, size, business limits
- Checks for duplicates
- Routes valid requests to Worker Lambda

Components:
- gate.py: DocumentGate (validation logic)

Note: Lambda handler lives in file_processor/lambdas/router/handler.py
"""

from file_processor.ingestion.gate import DocumentGate

__all__=["DocumentGate"]
