# file_processor/data_formatters/processors/document/chunker.py
"""
Document chunking strategies for RAG processing.

Primary: Header-based chunking (splits Markdown by ## headers)
Fallback: Recursive character splitting (for headerless documents)

Each chunk tracks start_char/end_char positions to match
Business Service's DocumentChunk model schema.
"""
import re
from typing import List, Optional

from file_processor.model.document_models import DocumentChunk
from shared_layer.logging import StructuredLogger

logger = StructuredLogger.get_logger("document-chunker")


class DocumentChunker:
    """Chunks parsed document text into RAG-ready pieces."""

    def __init__(self, max_chunk_tokens: int = 500, overlap_tokens: int = 50,
                 strategy: str = "header_based"):
        """
        Args:
            max_chunk_tokens: Maximum tokens per chunk (for recursive strategy).
            overlap_tokens: Token overlap between chunks (for recursive strategy).
            strategy: "header_based" or "recursive".
        """
        self.max_chunk_tokens = max_chunk_tokens
        self.overlap_tokens = overlap_tokens
        self.strategy = strategy

    def chunk(self, text: str) -> List[DocumentChunk]:
        """
        Chunk document text into DocumentChunk objects.
        Uses header-based splitting first; falls back to recursive if no headers found.

        Args:
            text: Clean text/Markdown from parser.

        Returns:
            List of DocumentChunk objects with start_char/end_char positions.
        """
        if not text or not text.strip():
            logger.warning("Empty text provided to chunker",
                            component="DocumentChunker")
            return []

        if self.strategy == "header_based":
            chunks = self._chunk_by_headers(text)
            if chunks:
                logger.info("Header-based chunking complete",
                             component="DocumentChunker",
                             chunks_count=len(chunks))
                return chunks
            logger.info("No headers found, falling back to recursive",
                         component="DocumentChunker")

        chunks = self._chunk_recursive(text)
        logger.info("Recursive chunking complete",
                     component="DocumentChunker",
                     chunks_count=len(chunks))
        return chunks

    def _chunk_by_headers(self, text: str) -> List[DocumentChunk]:
        """Split Markdown text by ## headers.
        Each section (header + content) becomes one chunk.
        If a section exceeds max_chunk_tokens, it gets sub-chunked recursively.
        Tracks start_char/end_char for each chunk."""

        # Split by ## headers (keep the header with its content)
        pattern = r'(?=^##\s+)'
        sections = re.split(pattern, text, flags=re.MULTILINE)

        # Filter empty sections
        sections = [s for s in sections if s.strip()]

        if len(sections) <= 1 and not text.strip().startswith("##"):
            return []

        chunks = []
        search_from = 0

        for section in sections:
            section_stripped = section.strip()
            start_pos = text.find(section_stripped, search_from)
            if start_pos == -1:
                start_pos = search_from
            end_pos = start_pos + len(section_stripped)
            search_from = end_pos

            heading = None
            lines = section_stripped.split("\n", 1)
            if lines[0].strip().startswith("##"):
                heading = lines[0].strip().lstrip("#").strip()

            approx_tokens = len(section_stripped.split())
            if approx_tokens > self.max_chunk_tokens * 1.5:
                sub_chunks = self._chunk_recursive(section_stripped, base_offset=start_pos)
                for sc in sub_chunks:
                    sc.heading = heading
                chunks.extend(sub_chunks)
            else:
                chunks.append(DocumentChunk(
                    chunk_index=0,
                    content=section_stripped,
                    content_length=len(section_stripped),
                    heading=heading,
                    start_char=start_pos,
                    end_char=end_pos,
                ))

        for i, chunk in enumerate(chunks):
            chunk.chunk_index = i

        return chunks

    def _chunk_recursive(self, text: str, base_offset: int = 0) -> List[DocumentChunk]:
        """Split text by approximate token count with overlap.
        Tracks start_char/end_char relative to base_offset."""

        words = text.split()
        if not words:
            return []

        chunks = []
        word_idx = 0
        chunk_index = 0

        # Build word→char_position mapping
        word_positions = []
        pos = 0
        for word in words:
            word_start = text.find(word, pos)
            if word_start == -1:
                word_start = pos
            word_positions.append(word_start)
            pos = word_start + len(word)

        while word_idx < len(words):
            end_word_idx = min(word_idx + self.max_chunk_tokens, len(words))
            chunk_words = words[word_idx:end_word_idx]
            chunk_text = " ".join(chunk_words).strip()

            if chunk_text:
                start_char = base_offset + word_positions[word_idx]
                last_word_pos = word_positions[end_word_idx - 1]
                end_char = base_offset + last_word_pos + len(words[end_word_idx - 1])

                chunks.append(DocumentChunk(
                    chunk_index=chunk_index,
                    content=chunk_text,
                    content_length=len(chunk_text),
                    start_char=start_char,
                    end_char=end_char,
                ))
                chunk_index += 1

            word_idx += max(1, self.max_chunk_tokens - self.overlap_tokens)

        return chunks
