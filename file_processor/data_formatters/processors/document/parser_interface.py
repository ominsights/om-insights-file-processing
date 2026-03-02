# file_processor/data_formatters/processors/document/parser_interface.py
"""
Pluggable document parser interface.

Primary: LlamaParseParser (SaaS — high quality Markdown from PDFs)
Fallback: BasicTextParser (simple text extraction when LlamaParse is unavailable)

Switch between them via the LLAMAPARSE_API_KEY env var or container config.
"""
import os
from abc import ABC, abstractmethod

from shared_layer.logging import StructuredLogger

logger = StructuredLogger.get_logger("document-parser")


class ParserInterface(ABC):
    """Abstract interface for document parsing.
    All parsers must return clean text (preferably Markdown) from raw file bytes."""

    @abstractmethod
    def parse(self, file_bytes: bytes, filename: str) -> str:
        """
        Parse a document file into clean text/Markdown.

        Args:
            file_bytes: Raw file content from S3.
            filename: Original filename (used to detect format).

        Returns:
            str: Clean text or Markdown representation of the document.
        """
        pass


class LlamaParseParser(ParserInterface):
    """Primary parser — calls LlamaParse API for high-quality PDF/DOC parsing.

    Returns clean Markdown with headers, tables, and structure preserved.
    Free tier: 1,000 pages/day. Paid: ~$0.003/page.
    """

    def __init__(self, api_key: str, result_type: str = "markdown"):
        self.api_key = api_key
        self.result_type = result_type

    def parse(self, file_bytes: bytes, filename: str) -> str:
        try:
            from llama_parse import LlamaParse
            import tempfile

            logger.info("Parsing via LlamaParse",
                         component="LlamaParseParser",
                         filename=filename,
                         result_type=self.result_type)

            suffix = os.path.splitext(filename)[1]
            with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
                tmp.write(file_bytes)
                tmp_path = tmp.name

            try:
                parser = LlamaParse(
                    api_key=self.api_key,
                    result_type=self.result_type,
                )
                documents = parser.load_data(tmp_path)

                if not documents:
                    raise ValueError(f"LlamaParse returned no documents for {filename}")

                combined_text = "\n\n".join(doc.text for doc in documents)
                logger.info("LlamaParse complete",
                             component="LlamaParseParser",
                             filename=filename,
                             pages=len(documents),
                             chars=len(combined_text))
                return combined_text

            finally:
                os.unlink(tmp_path)

        except ImportError:
            logger.error("llama-parse package not installed",
                          component="LlamaParseParser")
            raise
        except Exception as e:
            logger.error("LlamaParse failed",
                          component="LlamaParseParser",
                          filename=filename,
                          error=str(e))
            raise


class BasicTextParser(ParserInterface):
    """Fallback parser — basic text extraction for when LlamaParse is unavailable.

    Handles:
    - TXT files: direct decode
    - PDF files: uses PyMuPDF (fitz) for text extraction
    - DOCX files: uses python-docx for text extraction
    """

    def parse(self, file_bytes: bytes, filename: str) -> str:
        ext = os.path.splitext(filename)[1].lower()
        logger.info("Parsing via BasicTextParser",
                     component="BasicTextParser",
                     filename=filename,
                     format=ext)

        if ext == ".txt":
            return self._parse_txt(file_bytes)
        elif ext == ".pdf":
            return self._parse_pdf(file_bytes)
        elif ext in (".docx", ".doc"):
            return self._parse_docx(file_bytes)
        else:
            raise ValueError(f"Unsupported file format: {ext}")

    @staticmethod
    def _parse_txt(file_bytes: bytes) -> str:
        """Direct text decode with encoding detection."""
        import chardet
        detected = chardet.detect(file_bytes)
        encoding = detected.get("encoding", "utf-8") or "utf-8"
        return file_bytes.decode(encoding)

    @staticmethod
    def _parse_pdf(file_bytes: bytes) -> str:
        """Extract text from PDF using PyMuPDF."""
        try:
            import fitz  # PyMuPDF
            doc = fitz.open(stream=file_bytes, filetype="pdf")
            pages = []
            for page_num in range(len(doc)):
                page_text = doc[page_num].get_text()
                if page_text.strip():
                    pages.append(f"## Page {page_num + 1}\n\n{page_text}")
            doc.close()
            return "\n\n".join(pages)
        except ImportError:
            logger.error("PyMuPDF not installed",
                          component="BasicTextParser")
            raise

    @staticmethod
    def _parse_docx(file_bytes: bytes) -> str:
        """Extract text from DOCX using python-docx."""
        try:
            from docx import Document
            import io
            doc = Document(io.BytesIO(file_bytes))
            paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
            return "\n\n".join(paragraphs)
        except ImportError:
            logger.error("python-docx not installed",
                          component="BasicTextParser")
            raise
