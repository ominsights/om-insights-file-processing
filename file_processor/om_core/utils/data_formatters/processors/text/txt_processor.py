from typing import Dict, Any

from file_processor.adapters.s3_adapter import S3Adapter
from file_processor.om_core.utils.data_formatters.processors.text.spacy_processor import SpacyProcessor
from file_processor.om_core.utils.data_formatters.processors.text.txt_preprocessor import TextPreprocessor


class TXTProcessor:
    """Processes text files efficiently and applies Spacy NLP processing after text cleaning."""

    def __init__(self, s3_adapter: S3Adapter, logger):
        self.s3_adapter = s3_adapter
        self.logger = logger

    def process(self, bucket_name: str, file_key: str, dep_data_type: str) -> Dict[str, Any]:
        """
        Processes a TXT file from S3, applies cleaning, and runs Spacy NLP processing.

        Args:
            bucket_name: S3 bucket name
            file_key: S3 file key
            dep_data_type: Type of data being processed (e.g., reviews, FAQs)

        Returns:
            Dictionary containing structured NLP processed data.
        """
        try:
            self.logger.info(f"Processing {file_key} from {bucket_name}")

            # Read text file efficiently (chooses streaming vs. full read based on size)
            text_content = self.s3_adapter.get_file_content(bucket_name, file_key)

            # Preprocess raw text (cleaning, normalization, number conversions)
            cleaned_text = TextPreprocessor.preprocess(text_content)

            # Chunk large text into 1MB manageable batches (with overlap for context)
            text_batches = self.chunk_text(cleaned_text, chunk_size=1_000_000, overlap=50)

            # Process text with Spacy (NER, POS, Sentence Segmentation)
            processed_data = SpacyProcessor.process(text_batches)

            return {
                "file_key": file_key,
                "bucket_name": bucket_name,
                "structured_data": processed_data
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