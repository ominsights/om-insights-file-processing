import os
from file_processor.utils.data_formatters.processors.csv_processor import CSVProcessor
# Future processors
# from file_processor.utils.processors.txt_processor import TXTProcessor
# from file_processor.utils.processors.pdf_processor import PDFProcessor

class DataFormatter:
    """Handles different file formats and routes them to appropriate processors."""

    @staticmethod
    def process_file(bucket_name: str, file_key: str, file_format_type: str, dep_data_type: str,s3_adapter, logger):
        """
        Fetches the file from S3 and processes it.

        Args:
            bucket_name (str): S3 bucket name
            file_key (str): S3 file path
            file_format_type (str): File format type (csv, txt, pdf, etc.)
            s3_adapter (S3Adapter): S3 adapter to fetch file
            logger (Logger): Logger instance

        Returns:
            list: Processed data as JSON records.
        """
        try:
            logger.info(f"🔄 Fetching file from S3: s3://{bucket_name}/{file_key} (Format: {file_format_type})")

            # ✅ Retrieve file from S3
            file_content = s3_adapter.get_object(bucket_name, file_key)

            if not file_content:
                logger.error(f"❌ Failed to retrieve file: s3://{bucket_name}/{file_key}")
                raise ValueError(f"File retrieval failed for {file_key}")

            logger.info(f"✅ Successfully fetched file: {file_key}")

            # ✅ Route to the correct processor based on file format
            if file_format_type == "csv":
                return CSVProcessor.process_csv(file_content, dep_data_type, logger)
            # elif file_format_type == "txt":
            #     return TXTProcessor.process_txt(file_content, logger)
            # elif file_format_type == "pdf":
            #     return PDFProcessor.process_pdf(file_content, logger)

            logger.error(f"❌ Unsupported file format: {file_format_type}")
            raise ValueError(f"Unsupported file format: {file_format_type}")

        except Exception as e:
            logger.exception(f"❌ Error processing file {file_key}: {str(e)}")
            raise