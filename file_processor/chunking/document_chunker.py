# file_processor/chunking/document_chunker.py
"""
Document Chunker — Split text into RAG-ready chunks.

Strategies (auto-detected or configured):
  1. header_based: Splits Markdown by #{1,4} headers with section overlap
  2. paragraph: Splits plain text by paragraph boundaries (\\n\\n)
  3. recursive: Word-count splitting with overlap (final fallback)

Quality features:
  - Multi-level header support (#, ##, ###, ####)
  - Section overlap: tail of previous section prepended to next for cross-reference context
  - Page-aware: tags chunks with source page numbers from PAGE_BREAK markers
  - Contextual: section heading prepended to sub-chunks for self-contained retrieval
  - Format auto-detection: picks best strategy based on content structure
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
	  - Multi-level header splitting (# through ####)
	  - Paragraph-aware splitting for plain text
	  - Section overlap for cross-boundary context preservation
	  - Page-number tagging via PAGE_BREAK markers
	  - Contextual chunking: heading prepended to content for better retrieval
	  - Auto-detection of content format when strategy is 'auto'
	"""
	
	def __init__(self, max_chunk_tokens: int = 500, overlap_tokens: int = 50, strategy: str = "header_based",
			page_separator: str = PAGE_BREAK_MARKER, ):
		self.max_chunk_tokens=max_chunk_tokens
		self.overlap_tokens=overlap_tokens
		self.strategy=strategy
		self.page_separator=page_separator
	
	# ── Main Entry Point ────────────────────────────────────────────────────
	
	def chunk(self, text: str) -> List[DocumentChunk]:
		"""Chunk document text into DocumentChunk objects.

		Strategy resolution order:
		  1. If strategy='auto', detect format from content
		  2. If strategy='header_based', try headers → paragraph → recursive
		  3. If strategy='paragraph', try paragraphs → recursive
		  4. If strategy='recursive', go straight to recursive
		"""
		if not text or not text.strip():
			logger.warning("Empty text provided to chunker", component="DocumentChunker")
			return []
		
		# Build page map before stripping markers
		page_map=self._build_page_map(text)
		has_pages=len(page_map) > 1
		
		# Strip page break markers for clean chunking
		clean_text=text.replace(f"\n\n{self.page_separator}\n\n", "\n\n")
		clean_text=clean_text.replace(self.page_separator, "")
		
		# Resolve strategy
		effective_strategy=self._detect_strategy(clean_text) if self.strategy == "auto" else self.strategy
		
		chunks=self._execute_strategy(clean_text, effective_strategy)
		
		if has_pages:
			self._assign_page_numbers(chunks, page_map)
		
		logger.info("Chunking complete", component="DocumentChunker", strategy=effective_strategy,
					chunks_count=len(chunks), pages_detected=len(page_map), )
		return chunks
	
	def _execute_strategy(self, text: str, strategy: str) -> List[DocumentChunk]:
		"""Execute the chunking strategy with cascading fallback."""
		if strategy == "header_based":
			chunks=self._chunk_by_headers(text)
			if chunks:
				return chunks
			logger.info("No headers found, trying paragraph splitting", component="DocumentChunker")
			strategy="paragraph"  # cascade
		
		if strategy == "paragraph":
			chunks=self._chunk_by_paragraphs(text)
			if chunks:
				return chunks
			logger.info("No paragraph boundaries found, falling back to recursive", component="DocumentChunker")
		
		return self._chunk_recursive(text)
	
	# ── Format Auto-Detection ───────────────────────────────────────────────
	
	def _detect_strategy(self, text: str) -> str:
		"""Auto-detect the best chunking strategy based on content structure.
		- Has Markdown headers → header_based
		- Has paragraph breaks → paragraph
		- Else → recursive (word-count fallback)
		"""
		if re.search(r'^#{1,4}\s+', text, re.MULTILINE):
			return "header_based"
		if '\n\n' in text:
			return "paragraph"
		return "recursive"
	
	# ── Page-Awareness ──────────────────────────────────────────────────────
	
	def _build_page_map(self, text: str) -> List[int]:
		"""Build character positions (clean-text coords) where each page starts."""
		if self.page_separator not in text:
			return [0]
		
		positions=[0]
		full_sep=f"\n\n{self.page_separator}\n\n"
		sep=full_sep if full_sep in text else self.page_separator
		
		parts=text.split(sep)
		running_clean_pos=0
		for i, part in enumerate(parts[:-1]):
			running_clean_pos+=len(part)
			if sep == full_sep:
				running_clean_pos+=2  # "\n\n" replacement
			positions.append(running_clean_pos)
		
		return positions
	
	def _get_page_for_position(self, char_pos: int, page_map: List[int]) -> int:
		"""Given a character position in clean text, return 1-based page number."""
		page=1
		for i, page_start in enumerate(page_map):
			if char_pos >= page_start:
				page=i + 1
			else:
				break
		return page
	
	def _assign_page_numbers(self, chunks: List[DocumentChunk], page_map: List[int]):
		"""Assign page_number to each chunk based on start_char."""
		for chunk in chunks:
			chunk.page_number=self._get_page_for_position(chunk.start_char, page_map)
	
	# ── Header-Based Chunking (with multi-level + overlap) ──────────────────
	
	def _chunk_by_headers(self, text: str) -> List[DocumentChunk]:
		"""Split Markdown text by heading levels # through ####.

		Features:
		  - Supports #, ##, ###, #### headings
		  - Adds overlap: last N tokens of previous section prepended to next
		  - Prepends heading to sub-chunks for contextual retrieval
		  - Large sections are sub-chunked recursively
		"""
		# Split by any Markdown heading level (# through ####)
		pattern=r"(?=^#{1,4}\s+)"
		sections=re.split(pattern, text, flags=re.MULTILINE)
		sections=[s for s in sections if s.strip()]
		
		if len(sections) <= 1 and not re.match(r'^#{1,4}\s+', text.strip()):
			return []
		
		chunks: List[DocumentChunk]=[]
		search_from=0
		prev_tail=""  # Overlap: last N tokens of previous section
		
		for idx, section in enumerate(sections):
			section_stripped=section.strip()
			start_pos=text.find(section_stripped, search_from)
			if start_pos == -1:
				start_pos=search_from
			end_pos=start_pos + len(section_stripped)
			search_from=end_pos
			
			# Extract heading
			heading=None
			lines=section_stripped.split("\n", 1)
			if re.match(r'^#{1,4}\s+', lines[0].strip()):
				heading=lines[0].strip().lstrip("#").strip()
			
			# Build content WITH overlap from previous section
			if prev_tail and idx > 0:
				content_with_overlap=f"[...] {prev_tail}\n\n{section_stripped}"
			else:
				content_with_overlap=section_stripped
			
			# Compute the overlap tail for the NEXT section
			section_words=section_stripped.split()
			if len(section_words) > self.overlap_tokens:
				prev_tail=" ".join(section_words[-self.overlap_tokens:])
			else:
				prev_tail=section_stripped
			
			# Check if section needs sub-chunking
			approx_tokens=len(content_with_overlap.split())
			if approx_tokens > self.max_chunk_tokens * 1.5:
				sub_chunks=self._chunk_recursive(content_with_overlap, base_offset=start_pos)
				for sc in sub_chunks:
					sc.heading=heading
					if heading and not sc.content.startswith("#"):
						sc.content=f"## {heading}\n{sc.content}"
						sc.content_length=len(sc.content)
				chunks.extend(sub_chunks)
			else:
				chunks.append(
					DocumentChunk(chunk_index=0, content=content_with_overlap,
								  content_length=len(content_with_overlap),
								  heading=heading, start_char=start_pos, end_char=end_pos, ))
		
		for i, chunk in enumerate(chunks):
			chunk.chunk_index=i
		
		return chunks
	
	# ── Paragraph-Based Chunking ────────────────────────────────────────────
	
	def _chunk_by_paragraphs(self, text: str) -> List[DocumentChunk]:
		"""Split text by paragraph boundaries (\\n\\n), then merge adjacent
		paragraphs until approaching max_chunk_tokens.

		Preserves natural thought boundaries — never splits mid-paragraph
		unless a single paragraph exceeds the token limit.
		"""
		paragraphs=re.split(r'\n\n+', text)
		paragraphs=[p.strip() for p in paragraphs if p.strip()]
		
		if len(paragraphs) <= 1:
			return []  # No paragraph boundaries → fall through to recursive
		
		chunks: List[DocumentChunk]=[]
		current_paragraphs: List[str]=[]
		current_tokens=0
		chunk_start_char=0
		
		for para in paragraphs:
			para_tokens=len(para.split())
			
			# Single paragraph exceeds limit → flush current + sub-chunk the large one
			if para_tokens > self.max_chunk_tokens * 1.5:
				# Flush accumulated paragraphs first
				if current_paragraphs:
					chunk_text="\n\n".join(current_paragraphs)
					pos=text.find(chunk_text.split("\n\n")[0], chunk_start_char)
					if pos == -1:
						pos=chunk_start_char
					chunks.append(DocumentChunk(
						chunk_index=len(chunks), content=chunk_text, content_length=len(chunk_text),
						start_char=pos, end_char=pos + len(chunk_text), ))
					current_paragraphs=[]
					current_tokens=0
				
				# Sub-chunk the oversized paragraph
				para_pos=text.find(para, chunk_start_char)
				if para_pos == -1:
					para_pos=chunk_start_char
				sub_chunks=self._chunk_recursive(para, base_offset=para_pos)
				chunks.extend(sub_chunks)
				chunk_start_char=para_pos + len(para)
				continue
			
			# Would adding this paragraph exceed limit? → flush
			if current_tokens + para_tokens > self.max_chunk_tokens and current_paragraphs:
				chunk_text="\n\n".join(current_paragraphs)
				pos=text.find(current_paragraphs[0], chunk_start_char)
				if pos == -1:
					pos=chunk_start_char
				chunks.append(DocumentChunk(
					chunk_index=len(chunks), content=chunk_text, content_length=len(chunk_text),
					start_char=pos, end_char=pos + len(chunk_text), ))
				
				# Overlap: keep last paragraph for context continuity
				if self.overlap_tokens > 0 and current_paragraphs:
					last_para=current_paragraphs[-1]
					last_tokens=len(last_para.split())
					if last_tokens <= self.overlap_tokens:
						current_paragraphs=[last_para]
						current_tokens=last_tokens
						chunk_start_char=pos + len(chunk_text) - len(last_para)
					else:
						current_paragraphs=[]
						current_tokens=0
						chunk_start_char=pos + len(chunk_text)
				else:
					current_paragraphs=[]
					current_tokens=0
					chunk_start_char=pos + len(chunk_text)
			
			current_paragraphs.append(para)
			current_tokens+=para_tokens
		
		# Flush remaining
		if current_paragraphs:
			chunk_text="\n\n".join(current_paragraphs)
			pos=text.find(current_paragraphs[0], chunk_start_char)
			if pos == -1:
				pos=chunk_start_char
			chunks.append(DocumentChunk(
				chunk_index=len(chunks), content=chunk_text, content_length=len(chunk_text),
				start_char=pos, end_char=pos + len(chunk_text), ))
		
		# Re-index
		for i, chunk in enumerate(chunks):
			chunk.chunk_index=i
		
		return chunks
	
	# ── Recursive Chunking (final fallback) ─────────────────────────────────
	
	def _chunk_recursive(self, text: str, base_offset: int = 0) -> List[DocumentChunk]:
		"""Split text by approximate token count with overlap.
		Used as final fallback or for sub-chunking oversized sections."""
		words=text.split()
		if not words:
			return []
		
		chunks: List[DocumentChunk]=[]
		word_idx=0
		chunk_index=0
		
		# Build word→char_position mapping
		word_positions: List[int]=[]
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
				
				chunks.append(DocumentChunk(chunk_index=chunk_index, content=chunk_text,
											content_length=len(chunk_text),
											start_char=start_char, end_char=end_char, ))
				chunk_index+=1
			
			word_idx+=max(1, self.max_chunk_tokens - self.overlap_tokens)
		
		return chunks
