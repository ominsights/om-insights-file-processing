# file_processor/parsing/__init__.py
"""
Parsing Domain — Extract text from documents.

Implementations of ParserProtocol:
  - LlamaParseParser: High-quality Markdown from PDFs (primary)
  - BasicTextParser: PyMuPDF/python-docx fallback

To add a new parser: create a new file here, implement ParserProtocol,
and register it in the WorkerContainer DI config.
"""

from file_processor.parsing.llamaparse_parser import LlamaParseParser
from file_processor.parsing.basic_text_parser import BasicTextParser

__all__=["LlamaParseParser", "BasicTextParser", ]
