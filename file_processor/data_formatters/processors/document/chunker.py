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
from shared_layer.logging.logger import Logger

logger = Logger()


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
            logger.warning("Empty text provided to chunker")
            return []

        if self.strategy == "header_based":
            chunks = self._chunk_by_headers(text)
            if chunks:
                logger.info(f"Header-based chunking produced {len(chunks)} chunk(s)")
                return chunks
            # Fallback if no headers found
            logger.info("No headers found, falling back to recursive chunking")

        chunks = self._chunk_recursive(text)
        logger.info(f"Recursive chunking produced {len(chunks)} chunk(s)")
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
            # No headers found — return empty to trigger fallback
            return []

        chunks = []
        # Track character position in original text
        search_from = 0

        for section in sections:
            # Find this section's position in the original text
            section_stripped = section.strip()
            start_pos = text.find(section_stripped, search_from)
            if start_pos == -1:
                start_pos = search_from
            end_pos = start_pos + len(section_stripped)
            search_from = end_pos

            # Extract heading from section
            heading = None
            lines = section_stripped.split("\n", 1)
            if lines[0].strip().startswith("##"):
                heading = lines[0].strip().lstrip("#").strip()

            # If section is too long, sub-chunk it
            approx_tokens = len(section_stripped.split())
            if approx_tokens > self.max_chunk_tokens * 1.5:
                sub_chunks = self._chunk_recursive(section_stripped, base_offset=start_pos)
                for sc in sub_chunks:
                    sc.heading = heading
                chunks.extend(sub_chunks)
            else:
                chunks.append(DocumentChunk(
                    chunk_index=0,  # Re-indexed below
                    content=section_stripped,
                    content_length=len(section_stripped),
                    heading=heading,
                    start_char=start_pos,
                    end_char=end_pos,
                ))

        # Re-index all chunks sequentially
        for i, chunk in enumerate(chunks):
            chunk.chunk_index = i

        return chunks

    def _chunk_recursive(self, text: str, base_offset: int = 0) -> List[DocumentChunk]:
        """Split text by approximate token count with overlap.
        Uses whitespace splitting as a token approximation (good enough for chunking).
        Tracks start_char/end_char relative to base_offset.

        Args:
            text: Text to chunk.
            base_offset: Character offset in the original document (for sub-chunking).
        """

        words = text.split()
        if not words:
            return []

        chunks = []
        word_idx = 0
        chunk_index = 0

        # Build a word→char_position mapping for accurate start/end tracking
        word_positions = []
        pos = 0
        for word in words:
            word_start = text.find(word, pos)
            if word_start == -1:
                word_start = pos
            word_positions.append(word_start)
            pos = word_start + len(word)

        while word_idx < len(words):
            # Take up to max_chunk_tokens words
            end_word_idx = min(word_idx + self.max_chunk_tokens, len(words))
            chunk_words = words[word_idx:end_word_idx]
            chunk_text = " ".join(chunk_words).strip()

            if chunk_text:
                # Calculate character positions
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

            # Move forward by (max - overlap)
            word_idx += max(1, self.max_chunk_tokens - self.overlap_tokens)

        return chunks
