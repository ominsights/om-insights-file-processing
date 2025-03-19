from typing import Dict, Any, Union, SupportsIndex, List

from file_processor.om_core.utils.data_formatters.processors.text.txt_preprocessor import TextPreprocessor


class TXTProcessor:
    """Processor for handling TXT files with preprocessing before chunking."""

    def process(self, bucket_name: str, file_key: str, dep_data_type: str, s3_adapter, logger) -> Dict[str, Any]:
        """
        Process a TXT file from S3.

        Args:
            bucket_name: S3 bucket name
            file_key: S3 file key
            dep_data_type: Type of data being processed
            s3_adapter: Adapter for S3 operations
            logger: Logger instance

        Returns:
            Processed text data as a dictionary
        """
        try:
            logger.info(f"Downloading TXT file {file_key} from bucket {bucket_name}")
            text_content = s3_adapter.get_file_content(bucket_name, file_key)  # Fetch file from S3

            if not text_content:
                raise ValueError("File content is empty")

            # Preprocess text before chunking
            logger.info("Preprocessing text content")
            cleaned_text = TextPreprocessor.preprocess(text_content)
            # TODO: add spacy model here for better NLP
            # Chunking Logic (512-1024 words per segment)
            chunks = self.chunk_text(cleaned_text, chunk_size=768)  # Middle-ground size

            return {
                "file_key": file_key,
                "bucket_name": bucket_name,
                "chunks": chunks
            }

        except Exception as e:
            logger.error(f"Error processing TXT file {file_key}: {str(e)}")
            raise

    def chunk_text(self, text: str, chunk_size: int = 768) -> List[str]:
        """
        Splits the text into chunks of specified size.

        Args:
            text: The text to split into chunks
            chunk_size: The size of each chunk in words

        Returns:
            A list of text chunks
        """
        words = text.split()
        # Type ignore comment to suppress the warning
        return [" ".join(words[i: i + chunk_size]) for i in range(0, len(words), chunk_size)]  # type: ignore