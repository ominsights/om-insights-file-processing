# file_processor/parsing/basic_text_parser.py
"""Basic text parser — fallback when LlamaParse is unavailable.

Handles TXT (chardet), PDF (PyMuPDF), and DOCX (python-docx).
"""
import os

from file_processor.core.parser_protocol import ParserProtocol
from shared_layer.logging import StructuredLogger

logger=StructuredLogger.get_logger("basic-text-parser")


class BasicTextParser(ParserProtocol):
	"""Fallback parser — basic text extraction.

	Handles:
	- TXT files: direct decode with encoding detection
	- PDF files: PyMuPDF (fitz) text extraction
	- DOCX files: python-docx paragraph extraction
	"""
	
	def parse(self, file_bytes: bytes, filename: str) -> str:
		ext=os.path.splitext(filename)[1].lower()
		logger.info("Parsing via BasicTextParser", component="BasicTextParser", filename=filename, format=ext, )
		
		if ext==".txt":
			return self._parse_txt(file_bytes)
		elif ext==".pdf":
			return self._parse_pdf(file_bytes)
		elif ext == ".docx":
			return self._parse_docx(file_bytes)
		elif ext == ".doc":
			raise ValueError("Unsupported legacy Word format: .doc. Upload .docx instead.")
		else:
			raise ValueError(f"Unsupported file format: {ext}")
	
	@staticmethod
	def _parse_txt(file_bytes: bytes) -> str:
		"""Direct text decode with encoding detection."""
		import chardet
		
		detected=chardet.detect(file_bytes)
		encoding=detected.get("encoding", "utf-8") or "utf-8"
		return file_bytes.decode(encoding)
	
	@staticmethod
	def _parse_pdf(file_bytes: bytes) -> str:
		"""Extract text from PDF using PyMuPDF."""
		try:
			import fitz  # PyMuPDF
			
			doc=fitz.open(stream=file_bytes, filetype="pdf")
			pages=[]
			for page_num in range(len(doc)):
				page_text=doc[page_num].get_text()
				if page_text.strip():
					pages.append(f"## Page {page_num + 1}\n\n{page_text}")
			doc.close()
			return "\n\n".join(pages)
		except ImportError:
			logger.error("PyMuPDF not installed", component="BasicTextParser")
			raise
	
	@staticmethod
	def _parse_docx(file_bytes: bytes) -> str:
		"""Extract text from DOCX using python-docx."""
		try:
			from docx import Document
			import io
			
			doc=Document(io.BytesIO(file_bytes))
			paragraphs=[p.text for p in doc.paragraphs if p.text.strip()]
			return "\n\n".join(paragraphs)
		except ImportError:
			logger.error("python-docx not installed", component="BasicTextParser")
			raise
