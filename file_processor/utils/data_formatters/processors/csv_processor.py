import csv
import io
import json

class CSVProcessor:
    """Processes and validates CSV files."""

    @staticmethod
    def process_csv(file_content: bytes, logger):
        """
        Parses a CSV file, performs validation, and returns structured JSON records.

        Args:
            file_content (bytes): The raw CSV file content.
            logger (Logger): Logger instance.

        Returns:
            list: JSON records from the CSV.
        """
        try:
            logger.info("🔄 Starting CSV processing...")

            decoded_content = file_content.decode("utf-8")
            csv_reader = csv.DictReader(io.StringIO(decoded_content))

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
            required_fields = ["id", "name", "amount", "date"]
            missing_fields = [field for field in required_fields if field not in row or not row[field].strip()]

            if missing_fields:
                logger.warning(f"⚠️ Skipping row due to missing fields ({missing_fields}): {json.dumps(row)}")
                return None

            row["amount"] = float(row["amount"])  # Convert amount to float

            return row

        except ValueError as e:
            logger.warning(f"⚠️ Skipping row due to invalid data: {json.dumps(row)} - Error: {str(e)}")
            return None
        except Exception as e:
            logger.exception(f"❌ Unexpected error validating row: {json.dumps(row)} - Error: {str(e)}")
            return None