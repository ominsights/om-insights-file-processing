# file_processor/chunking/document_chunker.py
"""
Document Chunker — Split text into RAG-ready chunks.

Primary: Header-based chunking (splits Markdown by ## headers)
Fallback: Recursive character splitting (for headerless documents)

Page-aware: If text contains ---PAGE_BREAK--- markers (from LlamaParse page_separator),
chunks are tagged with source page numbers for citation support.

Contextual: Section headings are prepended to chunk content so each chunk is
self-contained and searchable by section name (e.g. "Indemnification").
"""
import re
from typing import List, Optional

from file_processor.core.chunker_protocol import ChunkerProtocol
from file_processor.models.document import DocumentChunk
from shared_layer.logging import StructuredLogger

logger=StructuredLogger.get_logger("document-chunker")

# Default page break marker — must match LlamaParseParser.page_separator
PAGE_BREAK_MARKER="---PAGE_BREAK---"


class DocumentChunker(ChunkerProtocol):
	"""Chunks parsed document text into RAG-ready pieces.

	Features:
	  - Header-based splitting (## headers → sections)
	  - Recursive fallback for headerless documents
	  - Page-number tagging via PAGE_BREAK markers
	  - Contextual chunking: heading prepended to content for better retrieval
	"""
	
	def __init__(self, max_chunk_tokens: int = 500, overlap_tokens: int = 50, strategy: str = "header_based",
			page_separator: str = PAGE_BREAK_MARKER, ):
		self.max_chunk_tokens=max_chunk_tokens
		self.overlap_tokens=overlap_tokens
		self.strategy=strategy
		self.page_separator=page_separator
	
	def chunk(self, text: str) -> List[DocumentChunk]:
		"""Chunk document text into DocumentChunk objects.
		Uses header-based splitting first; falls back to recursive if no headers found.
		Tags chunks with page_number if page break markers are present.
		"""
		if not text or not text.strip():
			logger.warning("Empty text provided to chunker", component="DocumentChunker")
			return []
		
		# Build page map: maps clean-text char positions → page numbers
		page_map=self._build_page_map(text)
		has_pages=len(page_map) > 1
		
		# Strip page break markers from text for clean chunking
		clean_text=text.replace(f"\n\n{self.page_separator}\n\n", "\n\n")
		clean_text=clean_text.replace(self.page_separator, "")
		
		if self.strategy == "header_based":
			chunks=self._chunk_by_headers(clean_text)
			if chunks:
				if has_pages:
					self._assign_page_numbers(chunks, page_map)
				logger.info("Header-based chunking complete", component="DocumentChunker",
							chunks_count=len(chunks), pages_detected=len(page_map), )
				return chunks
			logger.info("No headers found, falling back to recursive", component="DocumentChunker", )
		
		chunks=self._chunk_recursive(clean_text)
		if has_pages:
			self._assign_page_numbers(chunks, page_map)
		logger.info("Recursive chunking complete", component="DocumentChunker",
					chunks_count=len(chunks), pages_detected=len(page_map), )
		return chunks
	
	# ── Page-Awareness ──────────────────────────────────────────────────────
	
	def _build_page_map(self, text: str) -> List[int]:
		"""Build a list of character positions (in clean-text coords) where each page starts.
		Returns: [0, clean_pos_of_page2_start, clean_pos_of_page3_start, ...]
		If no page markers found, returns [0] (single page).
		"""
		if self.page_separator not in text:
			return [0]
		
		# Split text by the separator (with surrounding whitespace variants)
		# and compute where each page starts in the cleaned text
		positions=[0]
		# Try full separator pattern first (with surrounding newlines)
		full_sep=f"\n\n{self.page_separator}\n\n"
		if full_sep in text:
			sep=full_sep
		else:
			sep=self.page_separator
		
		parts=text.split(sep)
		running_clean_pos=0
		for i, part in enumerate(parts[:-1]):
			running_clean_pos+=len(part)
			# In cleaned text, the separator is replaced with "\n\n" (or nothing)
			if sep == full_sep:
				running_clean_pos+=2  # "\n\n" replacement
			positions.append(running_clean_pos)
		
		return positions
	
	def _get_page_for_position(self, char_pos: int, page_map: List[int]) -> int:
		"""Given a character position in clean text, return the 1-based page number."""
		page=1
		for i, page_start in enumerate(page_map):
			if char_pos >= page_start:
				page=i + 1
			else:
				break
		return page
	
	def _assign_page_numbers(self, chunks: List[DocumentChunk], page_map: List[int]):
		"""Assign page_number to each chunk based on its start_char position in clean text."""
		for chunk in chunks:
			chunk.page_number=self._get_page_for_position(chunk.start_char, page_map)
	
	# ── Header-Based Chunking ───────────────────────────────────────────────
	
	def _chunk_by_headers(self, text: str) -> List[DocumentChunk]:
		"""Split Markdown text by ## headers.
		Each section (header + content) becomes one chunk.
		If a section exceeds max_chunk_tokens, it gets sub-chunked recursively.
		Heading is prepended to content for contextual retrieval.
		"""
		# Split by ## headers (keep the header with its content)
		pattern=r"(?=^##\s+)"
		sections=re.split(pattern, text, flags=re.MULTILINE)
		
		# Filter empty sections
		sections=[s for s in sections if s.strip()]
		
		if len(sections) <= 1 and not text.strip().startswith("##"):
			return []
		
		chunks=[]
		search_from=0
		
		for section in sections:
			section_stripped=section.strip()
			start_pos=text.find(section_stripped, search_from)
			if start_pos == -1:
				start_pos=search_from
			end_pos=start_pos + len(section_stripped)
			search_from=end_pos
			
			heading=None
			lines=section_stripped.split("\n", 1)
			if lines[0].strip().startswith("##"):
				heading=lines[0].strip().lstrip("#").strip()
			
			approx_tokens=len(section_stripped.split())
			if approx_tokens > self.max_chunk_tokens * 1.5:
				sub_chunks=self._chunk_recursive(section_stripped, base_offset=start_pos)
				for sc in sub_chunks:
					sc.heading=heading
					# Contextual chunking: prepend heading to sub-chunk content
					if heading and not sc.content.startswith("##"):
						sc.content=f"## {heading}\n{sc.content}"
						sc.content_length=len(sc.content)
				chunks.extend(sub_chunks)
			else:
				# Content already includes the ## header line for header-based chunks
				chunks.append(
					DocumentChunk(chunk_index=0, content=section_stripped, content_length=len(section_stripped),
								  heading=heading, start_char=start_pos, end_char=end_pos, ))
		
		for i, chunk in enumerate(chunks):
			chunk.chunk_index=i
		
		return chunks
	
	def _chunk_recursive(self, text: str, base_offset: int = 0) -> List[DocumentChunk]:
		"""Split text by approximate token count with overlap.
		Tracks start_char/end_char relative to base_offset."""
		
		words=text.split()
		if not words:
			return []
		
		chunks=[]
		word_idx=0
		chunk_index=0
		
		# Build word→char_position mapping
		word_positions=[]
		pos=0
		for word in words:
			word_start=text.find(word, pos)
			if word_start == -1:
				word_start=pos
			word_positions.append(word_start)
			pos=word_start + len(word)
		
		while word_idx < len(words):
			end_word_idx=min(word_idx + self.max_chunk_tokens, len(words))
			chunk_words=words[word_idx:end_word_idx]
			chunk_text=" ".join(chunk_words).strip()
			
			if chunk_text:
				start_char=base_offset + word_positions[word_idx]
				last_word_pos=word_positions[end_word_idx - 1]
				end_char=base_offset + last_word_pos + len(words[end_word_idx - 1])
				
				chunks.append(DocumentChunk(chunk_index=chunk_index, content=chunk_text, content_length=len(chunk_text),
											start_char=start_char, end_char=end_char, ))
				chunk_index+=1
			
			word_idx+=max(1, self.max_chunk_tokens - self.overlap_tokens)
		
		return chunks
