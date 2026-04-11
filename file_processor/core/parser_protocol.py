# file_processor/core/parser_protocol.py
"""Protocol for document parsing implementations."""

from typing import Protocol, runtime_checkable


@runtime_checkable
class ParserProtocol(Protocol):
	"""Parse raw file bytes → clean Markdown text.

	Implementations: LlamaParseParser (primary), BasicTextParser (fallback).
	"""
	
	def parse(self, file_bytes: bytes, filename: str) -> str: ...
