# file_processor/parsing/llamaparse_parser.py
"""LlamaParse-based document parser — primary parsing strategy.

Calls the LlamaParse SaaS API for high-quality PDF/DOC → Markdown conversion.
Free tier: 1,000 pages/day. Paid: ~$0.003/page.
"""
import os

from file_processor.core.parser_protocol import ParserProtocol
from shared_layer.logging import StructuredLogger

logger=StructuredLogger.get_logger("llamaparse-parser")


class LlamaParseParser(ParserProtocol):
	"""Primary parser — calls LlamaParse API for high-quality PDF/DOC parsing.

	Returns clean Markdown with headers, tables, and structure preserved.
	"""
	
	def __init__(self, api_key: str, result_type: str = "markdown"):
		self.api_key=api_key
		self.result_type=result_type
	
	def parse(self, file_bytes: bytes, filename: str) -> str:
		try:
			from llama_parse import LlamaParse
			import tempfile
			
			logger.info("Parsing via LlamaParse", component="LlamaParseParser", filename=filename,
						result_type=self.result_type, )
			
			suffix=os.path.splitext(filename)[1]
			with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
				tmp.write(file_bytes)
				tmp_path=tmp.name
			
			try:
				parser=LlamaParse(api_key=self.api_key, result_type=self.result_type)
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
