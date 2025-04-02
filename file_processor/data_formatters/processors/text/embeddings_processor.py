from typing import List
from hashlib import sha256

from utils.adapters.bedrock_embedding_adapter import BedrockEmbeddingAdapter
from utils.logging.logger import Logger
logger = Logger()


class EmbeddingEnricher:
    """
    Safely enriches SpaCy-processed sentence batches with Titan embeddings.
    Each batch represents a 512-token chunk.
    """

    def __init__(self, batch_size: int = 10):
        """
        Args:
            batch_size (int): Number of texts to embed per Titan call.
        """
        self.batch_size = batch_size
        self.embedding_client = BedrockEmbeddingAdapter(model_id="amazon.titan-embed-text-v1")

    @staticmethod
    def _hash_text(text: str) -> str:
        """Generates a SHA-256 hash for input text to verify integrity later."""
        return sha256(text.encode("utf-8")).hexdigest()

    def enrich_with_embeddings(self, spacy_batches: List[dict]) -> List[dict]:
        """
        Appends a Titan embedding vector to each processed chunk in `spacy_batches`.

        Args:
            spacy_batches (List[dict]): List of processed text chunks.

        Returns:
            List[dict]: The same list, each with an appended `embedding` field.
        """
        logger.info("🔍 Starting batch embedding enrichment using Amazon Titan...")

        texts_to_embed = []
        batch_refs = []

        for idx, batch in enumerate(spacy_batches):
            text = " ".join(batch.get("sentences", []))
            text_hash = self._hash_text(text)
            batch["text_hash"] = text_hash  # Optional for validation

            texts_to_embed.append(text)
            batch_refs.append((idx, text_hash))

        for i in range(0, len(texts_to_embed), self.batch_size):
            batch_texts = texts_to_embed[i:i + self.batch_size]
            ref_slice = batch_refs[i:i + self.batch_size]

            # Call actual Titan embedding service
            embeddings = self.embedding_client.embed_batch(batch_texts)

            if len(embeddings) != len(batch_texts):
                raise RuntimeError(f"❌ Titan returned {len(embeddings)} embeddings for {len(batch_texts)} inputs")

            # Match embeddings back to the correct spacy_batch entries
            for (batch_idx, expected_hash), embedding in zip(ref_slice, embeddings):
                original_text = " ".join(spacy_batches[batch_idx]["sentences"])
                actual_hash = self._hash_text(original_text)

                if expected_hash != actual_hash:
                    raise ValueError(f"❌ Hash mismatch on chunk {batch_idx}. Embedding mismatch risk!")

                if not isinstance(embedding, list) or not all(isinstance(x, (float, int)) for x in embedding):
                    raise ValueError(f"❌ Invalid embedding format in batch {batch_idx}")

                spacy_batches[batch_idx]["embedding"] = embedding

        logger.info("✅ All embeddings added successfully.")
        return spacy_batches