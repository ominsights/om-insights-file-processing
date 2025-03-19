from typing import Dict, Any
from file_processor.om_core.utils.data_formatters.processors.csv.csv_processor import CSVProcessor
# Future processors
from file_processor.om_core.utils.data_formatters.processors.text.txt_processor import TXTProcessor
# from file_processor.utils.processors.pdf_processor import PDFProcessor

class ProcessorFactory:
    """Factory for creating file processors based on file format."""
    
    # Registry of processors
    _processors: Dict[str, Any] = {
        'csv': CSVProcessor,
        # 'json': JSONProcessor,
        # Add future processors here when implemented
        'txt': TXTProcessor,
        # 'pdf': PDFProcessor,
    }
    
    @classmethod
    def register_processor(cls, file_format: str, processor_class) -> None:
        """
        Register a new processor for a file format.
        
        Args:
            file_format: Format of the file (e.g., 'csv', 'json')
            processor_class: Class that implements the processor interface
        """
        cls._processors[file_format.lower()] = processor_class
    
    @classmethod
    def get_processor(cls, file_format: str):
        """
        Get the appropriate processor for the given file format.
        
        Args:
            file_format: Format of the file to process
            
        Returns:
            An instance of the appropriate processor
            
        Raises:
            ValueError: If no processor is available for the given format
        """
        processor_class = cls._processors.get(file_format.lower())
        if not processor_class:
            raise ValueError(f"No processor available for format: {file_format}")
        
        return processor_class()
    
    @classmethod
    def supported_formats(cls) -> list:
        """
        Get a list of supported file formats.
        
        Returns:
            List of supported file formats
        """
        return list(cls._processors.keys())