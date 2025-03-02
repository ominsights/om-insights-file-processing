import json
import boto3
import csv
import os
import logging
from typing import Dict, Any, Tuple

class Service:
    def __init__(self, repository):
        self.repository = repository
        self.logger = logging.getLogger()
        self.logger.setLevel(logging.INFO)
        self.s3_client = boto3.client("s3")
    
    def process_file(self, bucket_name: str, object_key: str) -> Tuple[bool, str]:
        """
        Process a file from S3
        
        Parameters:
        - bucket_name: S3 bucket name
        - object_key: S3 object key
        
        Returns:
        - Tuple of (success_status, error_message)
        """
        local_file_path = None
        try:
            # Validate file extension
            if not object_key.lower().endswith('.csv'):
                self.logger.warning(f"Skipping non-CSV file: {object_key}")
                return False, "Not a CSV file"

            # Download the file from S3
            local_file_path = f"/tmp/{os.path.basename(object_key)}"
            self.s3_client.download_file(bucket_name, object_key, local_file_path)
            self.logger.info(f"📥 Downloaded file to: {local_file_path}")

            # Process the CSV file
            self._process_csv_file(local_file_path)
            
            # TODO: Add repository calls to store processed data
            # self.repository.save_processed_data(...)
            
            return True, ""
            
        except Exception as e:
            self.logger.error(f"Error processing file: {str(e)}", exc_info=True)
            return False, str(e)
        
        finally:
            # Clean up the downloaded file
            if local_file_path and os.path.exists(local_file_path):
                try:
                    os.remove(local_file_path)
                    self.logger.info(f"Cleaned up temporary file: {local_file_path}")
                except Exception as e:
                    self.logger.warning(f"Failed to clean up file {local_file_path}: {str(e)}")
    
    def _process_csv_file(self, file_path: str) -> None:
        """
        Process the CSV file and extract data
        
        Parameters:
        - file_path: Path to the downloaded CSV file
        """
        try:
            with open(file_path, "r", newline="", encoding="utf-8") as csvfile:
                reader = csv.reader(csvfile)
                self.logger.info("📊 First 5 lines of CSV:")
                for i, row in enumerate(reader):
                    self.logger.info(f"Row {i+1}: {row}")
                    if i == 4:  # Stop after printing 5 rows
                        break
                
            # TODO: Add actual CSV processing logic here
            
        except UnicodeDecodeError:
            # Try with a different encoding if UTF-8 fails
            self.logger.warning("UTF-8 encoding failed, trying with ISO-8859-1")
            with open(file_path, "r", newline="", encoding="ISO-8859-1") as csvfile:
                reader = csv.reader(csvfile)
                self.logger.info("📊 First 5 lines of CSV (ISO-8859-1 encoding):")
                for i, row in enumerate(reader):
                    self.logger.info(f"Row {i+1}: {row}")
                    if i == 4:
                        break


# Scaling and Extending the Service Class:
# 1. Business Logic: As the application grows, implement more complex business logic in the service layer.
# 2. Validation: Add data validation to ensure the integrity and correctness of the data being processed.
# 3. Error Handling: Implement error handling to manage exceptions and ensure the service layer is robust.
# 4. Testing: Write unit tests for the service layer to ensure the business logic is correct and reliable.
# 5. Dependency Injection: Use dependency injection to pass different repository implementations for testing or scaling.