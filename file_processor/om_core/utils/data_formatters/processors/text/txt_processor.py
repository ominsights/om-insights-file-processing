from typing import Dict, Any, List
from transformers import AutoTokenizer

# Import your existing modules
from file_processor.om_core.utils.data_formatters.processors.text.sentiment_processor import SentimentProcessor
from file_processor.om_core.utils.data_formatters.processors.text.spacy_processor import SpacyProcessor
from file_processor.om_core.utils.data_formatters.processors.text.tfidf_processor import TFIDFProcessor
from file_processor.om_core.utils.data_formatters.processors.text.txt_preprocessor import TextPreprocessor


# -----------------------------
# NEW: Embedding Processor
# -----------------------------
class EmbeddingProcessor:
    """
    A simple processor to call Amazon Titan or a similar embedding model.
    For now, uses a placeholder get_titan_embedding function.
    """

    @staticmethod
    def get_titan_embedding(text: str) -> List[float]:
        """
        Placeholder for Amazon Titan embedding call.
        Replace with real code (e.g., AWS SDK / Amazon Bedrock integration).

        Args:
            text: The chunk of text to embed.

        Returns:
            A list of float values representing the embedding vector.
        """
        # TODO: Implement actual Titan Embedding call here.
        # For demonstration, we’ll return a dummy vector of length 768 with random floats
        import random
        return [random.random() for _ in range(768)]

    @staticmethod
    def embed_chunks(chunks: List[str]) -> List[List[float]]:
        """
        Iterates over chunks, calls Titan for each, and returns a list of embedding vectors.

        Args:
            chunks: A list of text chunks.

        Returns:
            A parallel list of embeddings (each a List[float]) in the same order as `chunks`.
        """
        embeddings = []
        for chunk in chunks:
            emb = EmbeddingProcessor.get_titan_embedding(chunk)
            embeddings.append(emb)
        return embeddings


class TXTProcessor:
    """Processes text files efficiently and applies Spacy NLP, Sentiment Analysis & Keyword Extraction."""

    def __init__(
            self,
            use_custom_ner: bool = False,
            hf_model_name: str = "bert-base-uncased"
    ):
        """
        Initializes the TXTProcessor.

        Args:
            use_custom_ner (bool): Flag to enable/disable custom NER models.
            hf_model_name (str): Hugging Face model name whose tokenizer we'll use for chunking.
                                 E.g., 'bert-base-uncased' or 'gpt2', etc.
        """
        self.use_custom_ner = use_custom_ner
        # Load a tokenizer to approximate Amazon Titan's tokenization approach
        self.tokenizer = AutoTokenizer.from_pretrained(hf_model_name)

    def process(
            self,
            bucket_name: str,
            file_key: str,
            dep_data_type: str,
            subscription: str,
            s3_adapter,
            logger
    ) -> Dict[str, Any]:
        """
        Processes a TXT file from S3, applies cleaning, runs Spacy NLP & Sentiment Analysis,
        extracts keywords, and obtains Titan embeddings for each chunk.

        Args:
            bucket_name (str): S3 bucket name
            file_key (str): S3 file key
            dep_data_type (str): data type for internal usage
            subscription (str): subscription level (basic, pro, premium)
            s3_adapter: custom adapter class for reading/writing S3
            logger: logger instance

        Returns:
            Dict[str, Any]: Processed results with structured data, sentiment, keywords,
                            and Titan embeddings for each chunk.
        """
        try:
            logger.info(f"Processing {file_key} from {bucket_name} with subscription: {subscription}")

            # 1. Read text from S3
            text_content = s3_adapter.get_file_content(bucket_name, file_key)

            # 2. Clean the text
            cleaned_text = TextPreprocessor.preprocess(text_content)

            # 3. Chunk the text using token-based splitting
            text_batches = self.chunk_text(cleaned_text)
            logger.info(f"Splitting text into {len(text_batches)} chunk(s) for processing...")

            # 4. Apply Spacy NLP Processing
            structured_data = SpacyProcessor.process(text_batches)

            # 5. Perform Sentiment Analysis (per chunk)
            sentiment_analysis = SentimentProcessor.analyze_batch(text_batches)

            # 6. Extract Named Entities from Spacy NER
            ner_keywords = {
                ent["text"]
                for batch in structured_data["structured_batches"]
                for ent in batch["named_entities"]
            }

            # 7. Extract Keywords using TF-IDF
            tfidf_processor = TFIDFProcessor()
            tfidf_keywords_dict = tfidf_processor.extract_keywords(text_batches)
            tfidf_keywords = set(tfidf_keywords_dict.keys())

            # 8. Basic subscription logic for final keywords
            if subscription == "basic":
                # Only TF-IDF keywords
                keywords = list(tfidf_keywords)

            elif subscription == "pro":
                # Combine TF-IDF + Named Entity keywords
                combined_keywords = tfidf_keywords | ner_keywords
                keywords = list(combined_keywords)

            elif subscription == "premium":
                # Future placeholder for advanced embedding-based keyword extraction
                keywords = ["TODO: Future BERT-based keyword extraction"]
            else:
                raise ValueError(f"Invalid subscription type: {subscription}")

            # 9. (NEW) For demonstration, call Titan for embeddings on each chunk
            titan_embeddings = EmbeddingProcessor.embed_chunks(text_batches)
            # Now you have a parallel list of embeddings for each chunk

            # 10. Package all results
            return {
                "file_key": file_key,
                "bucket_name": bucket_name,
                "structured_data": structured_data,
                "sentiment_analysis": sentiment_analysis,
                "keywords": keywords,
                "titan_embeddings": titan_embeddings
            }

        except Exception as e:
            logger.error(f"Error processing TXT file {file_key}: {str(e)}")
            raise

    def chunk_text(self, text: str, chunk_size: int = 800, overlap: int = 50) -> List[str]:
        """
        Splits text into chunks based on tokens, preserving a specified token overlap.

        Args:
            text (str): Full cleaned text.
            chunk_size (int): Maximum number of tokens per chunk (default 800).
            overlap (int): Number of tokens to overlap between chunks (default 50).

        Returns:
            List[str]: List of text chunks, each up to `chunk_size` tokens.
        """
        # 1. Convert text into token IDs (without special tokens)
        token_ids = self.tokenizer.encode(text, add_special_tokens=False)

        chunks = []
        idx = 0
        while idx < len(token_ids):
            # 2. Take up to 'chunk_size' tokens
            current_chunk_ids = token_ids[idx: idx + chunk_size]

            # 3. Decode the chunk back into a string
            chunk_str = self.tokenizer.decode(current_chunk_ids, skip_special_tokens=True)
            chunks.append(chunk_str.strip())

            # 4. Move forward by (chunk_size - overlap) tokens
            idx += (chunk_size - overlap)

        return chunks