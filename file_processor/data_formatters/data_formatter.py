# Future processors
# from file_processor.utils.processors.txt_processor import TXTProcessor
# from file_processor.utils.processors.pdf_processor import PDFProcessor

from file_processor.data_formatters.processor_factory import ProcessorFactory
from typing import Dict, Any, Optional

from utils.adapters.s3_adapter import S3Adapter
from utils.logging.logger import Logger
from dependency_injector.wiring import Provide

logger = Logger()  # Logger instance for logging

class DataFormatter:
    """Handles different file formats and routes them to appropriate processors."""
    def __init__(self,s3_adapter: S3Adapter= Provide['s3_adapter']):
        self.s3_adapter = s3_adapter

    @staticmethod
    def process_file(bucket_name: str, file_key: str, file_format_type: str, dep_data_type: str, subscription_type:str, s3_adapter: Optional[Any] = None) -> Dict[str, Any]:
        """
        Process a file from S3 based on its format type.

        Args:
            bucket_name: Name of the S3 bucket
            file_key: Key of the file in the S3 bucket
            file_format_type: Format of the file (e.g., 'csv', 'json')
            dep_data_type: Type of data being processed
            s3_adapter: Adapter for S3 operations
            logger: Logger instance for logging
            
        Returns:
            Processed data as a dictionary
            
        Raises:
            ValueError: If no processor is available for the given format
            Exception: If processing fails
        """
        try:
            # Get the appropriate processor using the factory
            processor = ProcessorFactory.get_processor(file_format_type)
            # Process the file
            logger.info(f"Processing {file_key} from {bucket_name} with {file_format_type} processor")
            processed_data = processor.process(bucket_name, file_key,dep_data_type,subscription_type, s3_adapter)
            return processed_data
            
        except ValueError as e:
            logger.error(f"Processor error: {str(e)}")
            raise
        except Exception as e:
            logger.error(f"Error processing file {file_key} from {bucket_name}: {str(e)}")
            raise
