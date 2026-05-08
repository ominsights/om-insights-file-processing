# file_processor/parsing/llamaparse_parser.py
"""LlamaParse-based document parser — primary parsing strategy.

Calls the LlamaParse SaaS API for high-quality PDF/DOC → Markdown conversion.
Free tier: 1,000 pages/day. Paid: ~$0.003/page.

SDK params used:
  - result_type: ResultType enum (MD, TXT, JSON, STRUCTURED)
  - parsing_instruction: LLM prompt for domain-specific extraction
  - language: OCR language (e.g. "en", "en,fr")
  - num_workers: parallel page processing (default 4)
  - skip_diagonal_text: ignore watermarks/stamps (default True)
  - page_separator: delimiter between pages (enables page-aware chunking)
  - page_prefix: prefix injected at start of each page (e.g. page number marker)
  - timeout_seconds: parser/API timeout budget, kept below Worker Lambda timeout
  - verbose: disable SDK printouts for clean Lambda logs
"""
import os

from file_processor.core.parser_protocol import ParserProtocol
from shared_layer.logging import StructuredLogger

logger=StructuredLogger.get_logger("llamaparse-parser")

# Map config string → ResultType enum
_RESULT_TYPE_MAP={"markdown": "MD", "md": "MD", "text": "TXT", "txt": "TXT", "json": "JSON",
				  "structured": "STRUCTURED", }


class LlamaParseParser(ParserProtocol):
	"""Primary parser — calls LlamaParse API for high-quality document parsing.

	Returns clean Markdown with headers, tables, and structure preserved.
	Accepts vertical-specific parsing_instruction for domain-tuned extraction.
	"""
	
	def __init__(self, api_key: str, result_type: str = "markdown", parsing_instruction: str = "", language: str = "en",
				 num_workers: int = 4, skip_diagonal_text: bool = True, verbose: bool = False,
				 page_separator: str = "\n\n---PAGE_BREAK---\n\n", page_prefix: str = "",
				 timeout_seconds: int = 240, ):
		self.api_key=api_key
		self.result_type_str=result_type
		self.parsing_instruction=parsing_instruction
		self.language=language
		self.num_workers=num_workers
		self.skip_diagonal_text=skip_diagonal_text
		self.verbose=verbose
		self.page_separator=page_separator
		self.page_prefix=page_prefix
		self.timeout_seconds=timeout_seconds
	
	def _resolve_result_type(self):
		"""Convert config string to ResultType enum. Fixes 'Expected ResultType, got str' error."""
		from llama_parse.utils import ResultType
		
		enum_name=_RESULT_TYPE_MAP.get(self.result_type_str.lower(), "MD")
		return ResultType[enum_name]
	
	def parse(self, file_bytes: bytes, filename: str) -> str:
		try:
			from llama_parse import LlamaParse
			import tempfile
			
			result_type=self._resolve_result_type()
			
			logger.info("Parsing via LlamaParse", component="LlamaParseParser", filename=filename,
						result_type=result_type.name, language=self.language, num_workers=self.num_workers,
						has_instruction=bool(self.parsing_instruction), )
			
			suffix=os.path.splitext(filename)[1]
			with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
				tmp.write(file_bytes)
				tmp_path=tmp.name
			
			try:
				# Build parser with all SDK options
				parser_kwargs={"api_key": self.api_key, "result_type": result_type, "language": self.language,
							   "num_workers": self.num_workers, "skip_diagonal_text": self.skip_diagonal_text,
							   "verbose": self.verbose, "page_separator": self.page_separator,
							   # Alignment note: managed parser timeouts must be shorter than the 300s
							   # Worker Lambda timeout so FP can mark the document failed/retryable
							   # instead of letting Lambda die mid-pipeline.
							   "max_timeout": self.timeout_seconds,
							   "job_timeout_in_seconds": self.timeout_seconds, }
				
				if self.page_prefix:
					parser_kwargs["page_prefix"]=self.page_prefix
				
				# Only pass parsing_instruction if provided (avoids empty prompt overhead)
				if self.parsing_instruction:
					parser_kwargs["parsing_instruction"]=self.parsing_instruction
				
				parser=LlamaParse(**parser_kwargs)
				documents=parser.load_data(tmp_path)
				
				if not documents:
					raise ValueError(f"LlamaParse returned no documents for {filename}")
				
				combined_text="\n\n".join(doc.text for doc in documents)
				logger.info("LlamaParse complete", component="LlamaParseParser", filename=filename,
							pages=len(documents), chars=len(combined_text), )
				return combined_text
			
			finally:
				os.unlink(tmp_path)
		
		except ImportError:
			logger.error("llama-parse package not installed", component="LlamaParseParser")
			raise
		except Exception as e:
			logger.error("LlamaParse failed", component="LlamaParseParser", filename=filename, error=str(e), )
			raise
