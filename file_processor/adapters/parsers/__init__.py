"""Document parser adapters."""

from file_processor.adapters.parsers.basic_text import BasicTextParser
from file_processor.adapters.parsers.llamaparse import LlamaParseParser

__all__ = ["BasicTextParser", "LlamaParseParser"]
