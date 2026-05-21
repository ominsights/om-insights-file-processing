"""File Processing contracts.

These protocols are the narrow boundaries between handlers, services,
processors, adapters, and repositories. Implementations live elsewhere.
"""

from file_processor.contracts.chunk_index import ChunkIndexProtocol
from file_processor.contracts.chunker import ChunkerProtocol
from file_processor.contracts.document_processor import DocumentProcessorProtocol
from file_processor.contracts.embedder import EmbedderProtocol
from file_processor.contracts.gate import GateProtocol
from file_processor.contracts.object_storage import ObjectStorageProtocol
from file_processor.contracts.parser import ParserProtocol
from file_processor.contracts.record_processor import RecordProcessorProtocol

__all__ = [
	"ChunkIndexProtocol",
	"ChunkerProtocol",
	"DocumentProcessorProtocol",
	"EmbedderProtocol",
	"GateProtocol",
	"ObjectStorageProtocol",
	"ParserProtocol",
	"RecordProcessorProtocol",
]
