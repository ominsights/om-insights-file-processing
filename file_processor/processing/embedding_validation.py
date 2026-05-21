"""Embedding provider output validation."""

from file_processor.exceptions import EmbeddingError
from file_processor.models.document import DocumentChunk, DocumentProcessingContext


class EmbeddingValidator:
	"""Fail before storage when provider output cannot support retrieval."""

	def __init__(self, model_id: str):
		self.model_id=model_id

	def validate(
		self,
		embeddings: list[list[float]],
		chunks: list[DocumentChunk],
		ctx: DocumentProcessingContext,
	) -> None:
		if len(embeddings) != len(chunks):
			raise EmbeddingError(
				message="Embedding provider returned a different number of vectors than chunks",
				model_id=self.model_id,
				details={"expected_chunks": len(chunks), "actual_embeddings": len(embeddings)},
				document_id=ctx.document_id,
			)

		expected_dimensions=None
		for chunk, embedding in zip(chunks, embeddings):
			if not embedding:
				raise EmbeddingError(
					message="Embedding provider returned an empty vector",
					model_id=self.model_id,
					chunk_index=chunk.chunk_index,
					document_id=ctx.document_id,
				)
			if expected_dimensions is None:
				expected_dimensions=len(embedding)
			elif len(embedding) != expected_dimensions:
				raise EmbeddingError(
					message="Embedding provider returned inconsistent vector dimensions",
					model_id=self.model_id,
					chunk_index=chunk.chunk_index,
					details={"expected_dimensions": expected_dimensions, "actual_dimensions": len(embedding)},
					document_id=ctx.document_id,
				)
