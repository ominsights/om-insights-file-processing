# file_processor/processing/__init__.py
"""
Processing Domain — Pipeline orchestrator.

The DocumentProcessor orchestrates the full RAG pipeline:
  Download → Parse → Chunk → Embed → Store → Update

Parser and chunker implementations live in their own domain folders:
  - file_processor.parsing   → LlamaParseParser, BasicTextParser
  - file_processor.chunking  → DocumentChunker
  - file_processor.processing → OpenAIEmbedder, BedrockEmbeddingAdapter

Lambda handler lives in file_processor/lambdas/worker/handler.py
"""
from file_processor.processing.pipeline import DocumentProcessor

__all__=["DocumentProcessor", ]
