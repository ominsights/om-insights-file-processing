"""Build embedding-only context without changing canonical chunk text."""

from typing import Any

from file_processor.models.document import DocumentChunk, DocumentProcessingContext

DEFAULT_CONTEXT_METADATA_KEYS={
	"document_type",
	"project_id",
	"source",
	"order_date",
	"order_number",
	"source_ref",
}


class EmbeddingContextBuilder:
	"""Build contextual text for embeddings and safe metadata passthrough."""

	def __init__(self, config: Any = None):
		self.config=config or {}

	def build_texts(self, chunks: list[DocumentChunk], ctx: DocumentProcessingContext) -> list[str]:
		"""Return provider input text while preserving original chunk.content."""
		embed_texts=[]
		for chunk in chunks:
			context_header=f"DOCUMENT TITLE: {ctx.filename}\n"
			context_header+=f"VERTICAL/DOMAIN: {ctx.vertical or 'general'}\n"
			if ctx.metadata:
				context_header+="TAGS:\n"
				for k, v in ctx.metadata.items():
					context_header+=f"- {k}: {v}\n"
			if chunk.heading:
				context_header+=f"SECTION: {chunk.heading}\n"
			embed_texts.append(f"{context_header}\nCONTENT:\n{chunk.content}")
		return embed_texts

	def safe_metadata(self, ctx: DocumentProcessingContext) -> dict[str, Any]:
		"""Return config-owned scalar metadata for retrieval provenance."""
		metadata=ctx.metadata or {}
		safe={}
		for key in self._context_metadata_keys():
			value=metadata.get(key)
			if isinstance(value, (str, int, float, bool)) or value is None:
				safe[key]=value
		return safe

	def _context_metadata_keys(self) -> set[str]:
		keys=self._cfg("context_metadata.allowed_keys", DEFAULT_CONTEXT_METADATA_KEYS)
		if isinstance(keys, str):
			return {key.strip() for key in keys.split(",") if key.strip()}
		try:
			return {str(key) for key in keys if str(key)}
		except TypeError:
			return set(DEFAULT_CONTEXT_METADATA_KEYS)

	def _cfg(self, dotted_key: str, default=None):
		keys=dotted_key.split(".")
		value=self.config
		for key in keys:
			if isinstance(value, dict):
				value=value.get(key)
			elif hasattr(value, key):
				value=getattr(value, key)
			else:
				return default
			if value is None:
				return default
		if callable(value) and not isinstance(value, (str, bytes)):
			try:
				return value() or default
			except Exception:
				return default
		return value
