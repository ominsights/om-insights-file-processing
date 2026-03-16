# file_processor/core/__init__.py
"""
Core module for File Processor.

Contains:
- interfaces.py: Protocol definitions for all components
"""

from file_processor.core.interfaces import (ParserProtocol, ChunkerProtocol, EmbedderProtocol, GateProtocol,
											DocumentProcessorProtocol, )

# VectorStoreProtocol is imported from shared_layer.repository
from shared_layer.repository import VectorStoreProtocol

__all__=["ParserProtocol", "ChunkerProtocol", "EmbedderProtocol", "VectorStoreProtocol", "GateProtocol",
		 "DocumentProcessorProtocol", ]