# file_processor/core/__init__.py
"""
Core module for File Processor.

Contains:
- interfaces.py: Protocol definitions for all components
- phases.py: Pipeline phase protocols (Gate, Parse, Chunk, Embed, Store)
"""

from file_processor.core.interfaces import (
    ParserProtocol,
    ChunkerProtocol,
    EmbedderProtocol,
    VectorStoreProtocol,
    GateProtocol,
    DocumentProcessorProtocol,
)

from file_processor.core.phases import (
    GatePhaseProtocol,
    ParsePhaseProtocol,
    ChunkPhaseProtocol,
    EmbedPhaseProtocol,
    StorePhaseProtocol,
)

__all__ = [
    # Interfaces
    "ParserProtocol",
    "ChunkerProtocol",
    "EmbedderProtocol",
    "VectorStoreProtocol",
    "GateProtocol",
    "DocumentProcessorProtocol",
    # Phases
    "GatePhaseProtocol",
    "ParsePhaseProtocol",
    "ChunkPhaseProtocol",
    "EmbedPhaseProtocol",
    "StorePhaseProtocol",
]
