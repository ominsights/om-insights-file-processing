from typing import Dict, Any

from file_processor.om_core.utils.data_formatters.processors.text.sentiment_processor import SentimentProcessor
from file_processor.om_core.utils.data_formatters.processors.text.spacy_processor import SpacyProcessor
from file_processor.om_core.utils.data_formatters.processors.text.tfidf_processor import TFIDFProcessor
from file_processor.om_core.utils.data_formatters.processors.text.txt_preprocessor import TextPreprocessor


class TXTProcessor:
    """Processes text files efficiently and applies Spacy NLP, Sentiment Analysis & Keyword Extraction."""

    def __init__(self, use_custom_ner: bool = False):
        """
        Initializes the TXTProcessor.

        Args:
            use_custom_ner (bool): Flag to enable/disable custom NER models.
        """
        self.use_custom_ner = use_custom_ner

    def process(self, bucket_name: str, file_key: str, dep_data_type: str,subscription: str, s3_adapter, logger) -> Dict[str, Any]:
        """Processes a TXT file from S3, applies cleaning, runs Spacy NLP & Sentiment Analysis."""
        try:
            logger.info(f"Processing {file_key} from {bucket_name} with subscription: {subscription}")

            # ✅ Read text from S3
            text_content = s3_adapter.get_file_content(bucket_name, file_key)
            cleaned_text = TextPreprocessor.preprocess(text_content)
            text_batches = self.chunk_text(cleaned_text)
            logger.info(f"Processing Text in batches for processing")
            # ✅ Apply Spacy NLP Processing
            structured_data = SpacyProcessor.process(text_batches, self.use_custom_ner)

            # ✅ Perform Sentiment Analysis
            sentiment_analysis = SentimentProcessor.analyze_batch(text_batches)

            # ✅ Extract Named Entities from Spacy NER
            ner_keywords = {
                ent["text"]
                for batch in structured_data["structured_batches"]
                for ent in batch["named_entities"]
            }

            # ✅ Extract Keywords using TF-IDF
            tfidf_processor = TFIDFProcessor()  # ✅ Instantiate before use
            tfidf_keywords_dict = tfidf_processor.extract_keywords(text_batches)  # ✅ Process all batches together
            tfidf_keywords = set(tfidf_keywords_dict.keys())  # Convert to set for merging

            # ✅ Apply subscription-based keyword extraction logic
            if subscription == "basic":
                keywords = list(tfidf_keywords)  # ✅ TF-IDF only (fastest method)

            elif subscription == "pro":
                # ✅ Combine TF-IDF with Named Entities for better search ranking
                combined_keywords = tfidf_keywords | ner_keywords  # ✅ Merge both sets correctly
                keywords = list(combined_keywords)

            elif subscription == "premium":
                # 🚀 Future Placeholder: BERT-based keyword extraction
                keywords = ["TODO: Future BERT-based keyword extraction"]
            else:
                raise ValueError(f"Invalid subscription type: {subscription}")
            return {
                "file_key": file_key,
                "bucket_name": bucket_name,
                "structured_data": structured_data,
                "sentiment_analysis": sentiment_analysis,
                "keywords": keywords  # ✅ Ensures JSON serialization safe
            }

        except Exception as e:
            logger.error(f"Error processing TXT file {file_key}: {str(e)}")
            raise

    def chunk_text(self, text: str, chunk_size: int = 1_000_000, overlap: int = 50) -> list:
        """
        Splits text into ~1MB chunks while maintaining 50-word overlap to preserve entity context.

        Args:
            text (str): Full cleaned text.
            chunk_size (int): Size of each chunk in characters (default ~1MB).
            overlap (int): Number of words to overlap between chunks (default 50).

        Returns:
            List[str]: List of text chunks.
        """
        words = text.split()
        return [" ".join(words[i: i + chunk_size]) for i in range(0, len(words), chunk_size - overlap)]  # type: ignore