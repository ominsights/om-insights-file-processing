from typing import Dict, Any
from file_processor.adapters.s3_adapter import S3Adapter
from file_processor.om_core.utils.data_formatters.processors.text.spacy_processor import SpacyProcessor
from file_processor.om_core.utils.data_formatters.processors.text.sentiment_processor import SentimentProcessor
from file_processor.om_core.utils.data_formatters.processors.text.tfidf_processor import TFIDFProcessor
from file_processor.om_core.utils.data_formatters.processors.text.txt_preprocessor import TextPreprocessor

class TXTProcessor:
    """Processes text files efficiently and applies Spacy NLP & Sentiment Analysis."""

    def __init__(self, s3_adapter: S3Adapter, logger):
        self.s3_adapter = s3_adapter
        self.logger = logger

    def process(self, bucket_name: str, file_key: str, dep_data_type: str,subscription: str, use_custom_ner: bool = False) -> Dict[str, Any]:
        """Processes a TXT file from S3, applies cleaning, runs Spacy NLP & Sentiment Analysis."""
        try:
            self.logger.info(f"Processing {file_key} from {bucket_name} with subscription: {subscription}")

            text_content = self.s3_adapter.get_file_content(bucket_name, file_key)
            cleaned_text = TextPreprocessor.preprocess(text_content)
            text_batches = self.chunk_text(cleaned_text)

            structured_data = SpacyProcessor.process(text_batches, use_custom_ner)
            sentiment_analysis = SentimentProcessor.analyze_batch(text_batches)

            # Apply NLP logic based on subscription type
            if subscription == "basic":
                # ✅ TF-IDF for keyword extraction (fast & simple)
                keywords = TFIDFProcessor.extract_keywords(text_batches)
            elif subscription == "pro":
                # ✅ TF-IDF + Spacy NER prioritization (More accurate)
                tfidf_keywords = TFIDFProcessor.extract_keywords(text_batches)
                ner_keywords = {ent["text"] for batch in structured_data["structured_batches"] for ent in batch["named_entities"]}
                keywords = {**tfidf_keywords, **ner_keywords}  # Combine both
            elif subscription == "premium":
                # 🚀 Future Placeholder: BERT-based semantic keyword extraction
                keywords = ["TODO: Future BERT-based keyword extraction"]
            else:
                raise ValueError(f"Invalid subscription type: {subscription}")
            return {
                "file_key": file_key,
                "bucket_name": bucket_name,
                "structured_data": structured_data,
                "sentiment_analysis": sentiment_analysis,
                "keywords": list(keywords)  # Convert set to list for JSON serialization
            }

        except Exception as e:
            self.logger.error(f"Error processing TXT file {file_key}: {str(e)}")
            raise

    def chunk_text(self, text: str, chunk_size: int = 1_000_000, overlap: int = 50) -> list:
        """
        Splits text into ~1MB chunks while maintaining 50-word overlap to preserve entity context.

        Args:
            text: Full cleaned text
            chunk_size: Size of each chunk in characters (default ~1MB)
            overlap: Number of words to overlap between chunks (default 50)

        Returns:
            List of text chunks.
        """
        words = text.split()
        return [" ".join(words[i: i + chunk_size]) for i in range(0, len(words), chunk_size - overlap)]  # type: ignore