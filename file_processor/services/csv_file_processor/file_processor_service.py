# import csv
# import json
# import logging
# import os
# from typing import Dict, Any
#
# import openai
# import pandas as pd
# from sentence_transformers import SentenceTransformer, util
#
# from file_processor.repository.dynamodb.file_repository import Repository
#
# # Configure logging
# logger = logging.getLogger()
# logger.setLevel(logging.INFO)
#
# class FileProcessorService:
#     """Service for processing files from S3 triggered by SQS events."""
#
#     def __init__(self, s3_client, repository: Repository):
#         """
#         Initialize the FileProcessorService.
#
#         Args:
#             s3_client: Boto3 S3 client
#             repository: Repository for data operations
#         """
#         self.s3_client = s3_client
#         self.repository = repository
#
#     def process_event(self, event: Dict[str, Any]) -> Dict[str, Any]:
#         """
#         Process the SQS event containing S3 notifications.
#
#         Args:
#             event: The SQS event data
#
#         Returns:
#             Dict with processing results
#         """
#         logger.info("🔹 **Received SQS Event:**")
#         logger.info(json.dumps(event, indent=2))  # Print the full SQS message
#
#         processed_count = 0
#         error_count = 0
#
#         for record in event.get("Records", []):
#             result = self._process_record(record)
#             if result["success"]:
#                 processed_count += 1
#             else:
#                 error_count += 1
#
#         return {
#             "statusCode": 200,
#             "body": json.dumps({
#                 "message": "Lambda processing complete",
#                 "processed_files": processed_count,
#                 "errors": error_count
#             })
#         }
#
#     def _process_record(self, record: Dict[str, Any]) -> Dict[str, Any]:
#         """
#         Process a single SQS record.
#
#         Args:
#             record: The SQS record to process
#
#         Returns:
#             Dict with processing result
#         """
#         local_file_path = None
#         try:
#             sqs_body = json.loads(record["body"])  # SQS message is a JSON string
#             s3_event = sqs_body["Records"][0]  # Extract S3 event details
#             bucket_name = s3_event["s3"]["bucket"]["name"]
#             object_key = s3_event["s3"]["object"]["key"]
#
#             logger.info(f"Processing file from Bucket: {bucket_name}, Key: {object_key}")
#
#             # Extract region, subscription, and business ID from S3 path
#             parts = object_key.split("/")
#             if len(parts) < 4:
#                 logger.warning(f"Skipping file with unexpected path structure: {object_key}")
#                 return {"success": False, "error": "Invalid file path structure"}
#
#             region, subscription, business_id, file_name = parts[:4]
#             # Validate file extension (only process CSV for now)
#             if not object_key.lower().endswith('.csv'):
#                 logger.warning(f"Skipping non-CSV file: {object_key}")
#                 return {"success": True, "skipped": True}
#
#             # Download the file from S3
#             local_file_path = f"/tmp/{os.path.basename(object_key)}"
#             self.s3_client.download_file(bucket_name, object_key, local_file_path)
#             logger.info(f"📥 Downloaded file to: {local_file_path}")
#
#             # Process the CSV file
#             self._process_csv_file(local_file_path)
#
#             # ✅ Store metadata in DynamoDB
#             s3_path = f"s3://{bucket_name}/{object_key}"
#             self.repository.save_metadata(business_id, file_name, region, subscription, "Processed", s3_path)
#
#             return {"success": True}
#
#         except Exception as e:
#             logger.error(f"Error processing message: {str(e)}", exc_info=True)
#             return {"success": False, "error": str(e)}
#
#         finally:
#             # Clean up the downloaded file
#             if local_file_path and os.path.exists(local_file_path):
#                 try:
#                     os.remove(local_file_path)
#                     logger.info(f"Cleaned up temporary file: {local_file_path}")
#                 except Exception as e:
#                     logger.warning(f"Failed to clean up file {local_file_path}: {str(e)}")
#
#     def _process_csv_file(self, file_path: str) -> None:
#         """
#         Process a CSV file.
#
#         Args:
#             file_path: Path to the CSV file
#         """
#         try:
#             with open(file_path, "r", newline="", encoding="utf-8") as csvfile:
#                 reader = csv.reader(csvfile)
#                 logger.info("📊 First 5 lines of CSV:")
#                 for i, row in enumerate(reader):
#                     logger.info(f"Row {i + 1}: {row}")
#                     if i == 4:  # Stop after printing 5 rows
#                         break
#         except UnicodeDecodeError:
#             logger.warning("UTF-8 encoding failed, trying with ISO-8859-1")
#             with open(file_path, "r", newline="", encoding="ISO-8859-1") as csvfile:
#                 reader = csv.reader(csvfile)
#                 logger.info("📊 First 5 lines of CSV (ISO-8859-1 encoding):")
#                 for i, row in enumerate(reader):
#                     logger.info(f"Row {i + 1}: {row}")
#                     if i == 4:
#                         break
#
# #TODO: Finalize what is the best choice for CSV column header mapping standardization for any given set.
#     STANDARD_COLUMNS = ["transaction_id", "product", "sales", "transaction_date"]
#     def standardize_headers(headers, standard_columns):
#         """
#         Matches column headers to the best standard column using NLP similarity.
#
#         :param headers: List of column names from the CSV
#         :param standard_columns: List of standard column names
#         :return: Dictionary mapping original names to best-matching standard names
#         """
#         # Load the embedding model (fast and optimized for semantic similarity)
#         embedding_model_for_csv_headers_standardization = SentenceTransformer("all-MiniLM-L6-v2")
#         # Generate embeddings for input headers and standard column names
#         header_embeddings = embedding_model_for_csv_headers_standardization.encode(headers, convert_to_tensor=True)
#         standard_embeddings = embedding_model_for_csv_headers_standardization.encode(standard_columns, convert_to_tensor=True)
#
#         updated_headers = {}
#
#         # Match each header to the closest standard column
#         for i, header in enumerate(headers):
#             similarities = util.pytorch_cos_sim(header_embeddings[i], standard_embeddings)
#             best_match_idx = similarities.argmax().item()
#             updated_headers[header] = standard_columns[best_match_idx]
#
#         return updated_headers
#
#     def standardize_headers_gpt(headers, standard_columns):
#         openai.api_key = "your_api_key"
#         """
#         Uses GPT-4 to match headers to the best standard column.
#         """
#         prompt = f"""
#         I have the following column headers: {headers}.
#         I need to match them to the best-fitting column name from this list: {standard_columns}.
#         Return a JSON object where each original column is mapped to the best-matching standard column.
#         """
#
#         response = openai.ChatCompletion.create(
#             model="gpt-4",
#             messages=[{"role": "user", "content": prompt}]
#         )
#
#         return response['choices'][0]['message']['content']
#
#     def standardize_headers_with_confidence(self, headers, standard_columns, threshold=0.75):
#         """
#         Matches CSV headers to the best standard column using NLP similarity and provides confidence scores.
#
#         :param headers: List of column names from the CSV
#         :param standard_columns: List of standard column names
#         :param threshold: Minimum confidence score to accept a match
#         :return: Dictionary mapping original names to standardized names with confidence scores
#         """
#         embedding_model_for_csv_headers_standardization = SentenceTransformer("all-MiniLM-L6-v2")
#
#         # Generate embeddings for headers and standard column names
#         header_embeddings = embedding_model_for_csv_headers_standardization.encode(headers, convert_to_tensor=True)
#         standard_embeddings = embedding_model_for_csv_headers_standardization.encode(standard_columns, convert_to_tensor=True)
#
#         updated_headers = {}
#         flagged_mappings = []
#
#         # Match each header to the closest standard column
#         for i, header in enumerate(headers):
#             similarities = util.pytorch_cos_sim(header_embeddings[i], standard_embeddings)
#             best_match_idx = similarities.argmax().item()
#             confidence = similarities[0][best_match_idx].item()  # Confidence score (0-1)
#
#             best_match = standard_columns[best_match_idx]
#             updated_headers[header] = {"standard_name": best_match, "confidence": confidence}
#
#             # Flag headers if confidence is below the threshold
#             if confidence < threshold:
#                 flagged_mappings.append({"original": header, "suggested": best_match, "confidence": confidence})
#
#         return updated_headers, flagged_mappings
#
#
#     def rename_csv_headers_with_confidence(self,file_path, output_path, standard_columns, threshold=0.75):
#         """
#         Reads a CSV file, renames its headers based on AI matching with confidence scores,
#         and logs uncertain matches.
#
#         :param file_path: Path to input CSV
#         :param output_path: Path to save modified CSV
#         :param standard_columns: List of standard column names
#         :param threshold: Minimum confidence score to accept a match
#         """
#         # Load CSV
#         df = pd.read_csv(file_path)
#
#         # Get original headers
#         original_headers = list(df.columns)
#
#         # Get standardized headers using AI model
#         standardized_headers, flagged_mappings = self.standardize_headers_with_confidence(original_headers, standard_columns,
#                                                                                                threshold)
#
#         # Apply only high-confidence mappings
#         confirmed_mappings = {col: mapping["standard_name"] for col, mapping in standardized_headers.items() if
#                               mapping["confidence"] >= threshold}
#
#         # Rename columns
#         df.rename(columns=confirmed_mappings, inplace=True)
#
#         # Save modified CSV
#         df.to_csv(output_path, index=False)
#
#         print(f"✅ CSV saved with standardized headers: {output_path}")
#
#         # Log flagged mappings for review
#         if flagged_mappings:
#             print("⚠️ Some mappings have low confidence and require manual review:")
#             print(json.dumps(flagged_mappings, indent=2))
#
#         return flagged_mappings  # Return flagged mappings for review
