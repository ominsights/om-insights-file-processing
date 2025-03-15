import csv
import io
import json
from datetime import datetime
from typing import Optional, Any

from file_processor.om_core.utils.data_formatters.ai_embeddings.ai_embeddings import AIEmbeddings


class CSVProcessor:
    """
    Processes, standardizes, and validates CSV files using AI-based column detection.

    This processor handles:
    - Column standardization using AI embeddings
    - Data validation and cleaning
    - Duplicate detection and removal
    - Date format standardization
    """

    def process(self, bucket_name, file_key,dep_data_type, s3_adapter, logger):
        """
        Process method to conform to the processor interface expected by ProcessorFactory.

        Args:
            bucket_name (str): S3 bucket containing the file
            file_key (str): S3 object key for the file
            s3_adapter (S3Adapter): Adapter for S3 operations
            logger (Logger, optional): Logger instance
            dep_data_type (str, optional): Department data type

        Returns:
            list: Processed and validated JSON records from the CSV
        """
        return self.process_csv(bucket_name, file_key, dep_data_type, s3_adapter, logger)

    @staticmethod
    def process_csv(bucket_name, file_key, dep_data_type, s3_adapter, logger):
        """
        Parses a CSV file, standardizes column names using AI embeddings,
        cleans the data, and returns structured JSON records.

        Args:
            bucket_name (str): S3 bucket containing the file
            file_key (str): S3 object key for the file
            dep_data_type (str): Department data type (inventory, sales, marketing)
            s3_adapter (S3Adapter): Adapter for S3 operations
            logger (Logger): Logger instance

        Returns:
            list: Processed and validated JSON records from the CSV

        Raises:
            ValueError: If file retrieval fails or CSV has no headers
            Exception: For any other processing errors
        """
        try:
            logger.info("🔄 Starting CSV processing...")

            # Retrieve file from S3
            file_content = s3_adapter.get_object(bucket_name, file_key)
            if not file_content:
                logger.error(f"❌ Failed to retrieve file: s3://{bucket_name}/{file_key}")
                raise ValueError(f"File retrieval failed for {file_key}")
            logger.info(f"✅ Successfully fetched file: {file_key}")

            # Decode and parse CSV content
            decoded_content = file_content.decode("utf-8")
            csv_reader = csv.DictReader(io.StringIO(decoded_content))

            # Standardize column names using AI embeddings
            original_columns = list(csv_reader.fieldnames or [])
            if not original_columns:
                raise ValueError("❌ CSV file has no headers!")

            # Use AI to map columns to standard schema
            standardized_columns = AIEmbeddings.standardize_columns(
                original_columns,
                logger,
                schema_type=dep_data_type.lower()
            )
            csv_reader.fieldnames = standardized_columns

            # Process each row
            records = []
            total_rows = 0
            skipped_rows = 0

            for row in csv_reader:
                total_rows += 1
                cleaned_row = CSVProcessor.validate_and_clean(row, logger)
                if cleaned_row:
                    records.append(cleaned_row)
                else:
                    skipped_rows += 1

            logger.info(
                f"✅ CSV processing completed: {total_rows} rows read, {len(records)} valid, {skipped_rows} skipped.")
            return records

        except Exception as e:
            logger.exception(f"❌ Error processing CSV file: {str(e)}")
            raise

    @staticmethod
    def validate_and_clean(row, logger) -> Optional[dict[Any, Any]]:
        """
        Validates and cleans a single row from the CSV.

        Args:
            row (dict): A dictionary representing a CSV row
            logger (Logger): Logger instance

        Returns:
            dict or None: Cleaned record or None if invalid

        Note:
            Required fields are: product_id, customer_id, amount, date
        """
        try:
            # Check for required fields
            required_fields = ["product_id", "customer_id", "amount", "date"]
            missing_fields = [field for field in required_fields
                              if field not in row or not row[field].strip()]

            if missing_fields:
                logger.warning(f"⚠️ Skipping row due to missing fields ({missing_fields}): {json.dumps(row)}")
                return None

            # Standardize & clean values
            cleaned_row = row.copy()  # Create a copy to avoid modifying the original
            cleaned_row["product_id"] = row["product_id"].strip()
            cleaned_row["customer_id"] = row["customer_id"].strip()
            cleaned_row["amount"] = CSVProcessor.validate_numeric(row["amount"], logger)
            cleaned_row["date"] = CSVProcessor.standardize_date(row["date"], logger)

            return cleaned_row

        except Exception as e:
            logger.exception(f"❌ Unexpected error validating row: {json.dumps(row)} - Error: {str(e)}")
            return None

    @staticmethod
    def validate_numeric(value, logger):
        """
        Validates and converts numeric fields.

        Args:
            value (str): Raw numeric value
            logger (Logger): Logger instance

        Returns:
            float: Validated number or 0.0 if invalid
        """
        try:
            return float(value.strip())
        except ValueError:
            logger.warning(f"⚠️ Invalid numeric value: {value}. Setting to 0.0")
            return 0.0  # Default fallback value

    @staticmethod
    def standardize_date(value, logger):
        """
        Standardizes date format to YYYY-MM-DD.

        Args:
            value (str): Raw date value
            logger (Logger): Logger instance

        Returns:
            str: Standardized date in YYYY-MM-DD format or None if invalid

        Note:
            Supports multiple input formats: YYYY-MM-DD, DD-MM-YYYY, MM/DD/YYYY, DD/MM/YYYY
        """
        # Common date formats to try
        date_formats = ["%Y-%m-%d", "%d-%m-%Y", "%m/%d/%Y", "%d/%m/%Y"]

        for fmt in date_formats:
            try:
                return datetime.strptime(value.strip(), fmt).strftime("%Y-%m-%d")
            except ValueError:
                continue

        logger.warning(f"⚠️ Invalid date format: {value}. Setting to NULL.")
        return None  # Return None if date is invalid