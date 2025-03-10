import csv
import io
import json
from typing import Optional, Sequence

import numpy as np
from datetime import datetime
from file_processor.utils.data_formatters.ai_embeddings.ai_embeddings import AIEmbeddings  # AI column detection utility

class CSVProcessor:
    """Processes, standardizes, and validates CSV files using AI-based column detection."""

    @staticmethod
    def process_csv(file_content: bytes, logger):
        """
        Parses a CSV file, standardizes column names using AI embeddings,
        cleans the data, and returns structured JSON records.

        Args:
            file_content (bytes): The raw CSV file content.
            logger (Logger): Logger instance.

        Returns:
            list: JSON records from the CSV.
        """
        try:
            logger.info("🔄 Starting CSV processing...")

            # ✅ Decode file content
            decoded_content = file_content.decode("utf-8")
            csv_reader = csv.DictReader(io.StringIO(decoded_content))
            # ✅ Standardize column names using AI embeddings
            original_columns = list(csv_reader.fieldnames or [])  # Explicit conversion to list
            if not original_columns:
                raise ValueError("❌ CSV file has no headers!")

            standardized_columns = AIEmbeddings.standardize_columns(original_columns, logger)
            csv_reader.fieldnames = standardized_columns  # Rename columns dynamically

            records = []
            total_rows = 0
            skipped_rows = 0
            seen_records = set()  # ✅ To track duplicates

            for row in csv_reader:
                total_rows += 1
                cleaned_row = CSVProcessor.validate_and_clean(row, logger)

                if cleaned_row:
                    # ✅ Remove duplicates based on ID
                    record_id = cleaned_row["product_id"]
                    if record_id in seen_records:
                        logger.warning(f"⚠️ Skipping duplicate record with ID: {record_id}")
                        skipped_rows += 1
                        continue

                    seen_records.add(record_id)
                    records.append(cleaned_row)
                else:
                    skipped_rows += 1

            logger.info(f"✅ CSV processing completed: {total_rows} rows read, {len(records)} valid, {skipped_rows} skipped.")
            return records

        except Exception as e:
            logger.exception(f"❌ Error processing CSV file: {str(e)}")
            raise

    @staticmethod
    def validate_and_clean(row, logger):
        """
        Validates and cleans a single row from the CSV.

        Args:
            row (dict): A dictionary representing a CSV row.
            logger (Logger): Logger instance.

        Returns:
            dict or None: Cleaned record or None if invalid.
        """
        try:
            required_fields = ["product_id", "customer_id", "amount", "date"]
            missing_fields = [field for field in required_fields if field not in row or not row[field].strip()]

            if missing_fields:
                logger.warning(f"⚠️ Skipping row due to missing fields ({missing_fields}): {json.dumps(row)}")
                return None

            # ✅ Standardize & clean values
            row["product_id"] = row["product_id"].strip()  # Remove leading/trailing spaces
            row["customer_id"] = row["customer_id"].strip()
            row["amount"] = CSVProcessor.validate_numeric(row["amount"], logger)  # Convert amount to float
            row["date"] = CSVProcessor.standardize_date(row["date"], logger)  # Convert date to YYYY-MM-DD format

            return row

        except Exception as e:
            logger.exception(f"❌ Unexpected error validating row: {json.dumps(row)} - Error: {str(e)}")
            return None

    @staticmethod
    def validate_numeric(value, logger):
        """
        Validates and converts numeric fields.

        Args:
            value (str): Raw numeric value.
            logger (Logger): Logger instance.

        Returns:
            float: Validated number or 0.0 if invalid.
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
            value (str): Raw date value.
            logger (Logger): Logger instance.

        Returns:
            str: Standardized date in YYYY-MM-DD format or None if invalid.
        """
        date_formats = ["%Y-%m-%d", "%d-%m-%Y", "%m/%d/%Y", "%d/%m/%Y"]

        for fmt in date_formats:
            try:
                return datetime.strptime(value.strip(), fmt).strftime("%Y-%m-%d")
            except ValueError:
                continue

        logger.warning(f"⚠️ Invalid date format: {value}. Setting to NULL.")
        return None  # Return None if date is invalid