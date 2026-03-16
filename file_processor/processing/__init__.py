# file_processor/processing/__init__.py
"""
Processing Domain - Worker Lambda components.

This module contains the heavy processing pipeline:
- Parser: Extract text from documents (LlamaParse, BasicText)
- Chunker: Split text into semantic chunks
- Pipeline: DocumentProcessor (orchestrates full pipeline)
- Handler: Worker Lambda entry point
"""
from file_processor.processing.chunker import DocumentChunker
from file_processor.processing.parser import ParserInterface, LlamaParseParser, BasicTextParser
from file_processor.processing.pipeline import DocumentProcessor

__all__=["ParserInterface", "LlamaParseParser", "BasicTextParser", "DocumentChunker", "DocumentProcessor", ]