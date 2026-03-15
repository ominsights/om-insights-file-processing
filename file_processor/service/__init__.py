# file_processor/service/__init__.py
"""
Service layer for File Processor.

Contains the main orchestration service that coordinates
the document processing pipeline.
"""

from file_processor.service.document_processing_service import DocumentProcessingService

__all__ = ["DocumentProcessingService"]
