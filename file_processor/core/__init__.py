# file_processor/core/__init__.py
"""
Core module — Protocol definitions for all pipeline components.

Each protocol lives in its own file for modularity:
  - parser_protocol.py    → ParserProtocol
  - chunker_protocol.py   → ChunkerProtocol
  - embedder_protocol.py  → EmbedderProtocol
  - gate_protocol.py      → GateProtocol
  - processor_protocol.py → DocumentProcessorProtocol

VectorStoreProtocol is defined in file_processor.core.vector_store_protocol.
"""

from file_processor.core.chunker_protocol import ChunkerProtocol
from file_processor.core.embedder_protocol import EmbedderProtocol
from file_processor.core.gate_protocol import GateProtocol
from file_processor.core.parser_protocol import ParserProtocol
from file_processor.core.processor_protocol import DocumentProcessorProtocol
from file_processor.core.vector_store_protocol import VectorStoreProtocol

__all__=["ParserProtocol", "ChunkerProtocol", "EmbedderProtocol", "VectorStoreProtocol", "GateProtocol",
		 "DocumentProcessorProtocol", ]
