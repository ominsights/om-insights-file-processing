import csv
import json
import logging
import os
from typing import Dict, Any, Tuple, List

import openai
import pandas as pd
from sentence_transformers import SentenceTransformer, util

from file_processor.repository.dynamodb.dynamo_repository import Repository

# Configure logging
logger = logging.getLogger()
logger.setLevel(logging.INFO)


class CSVFileProcessorService:
    """Service for processing files from S3 triggered by SQS events."""

    STANDARD_COLUMNS = ["transaction_id", "product", "sales", "transaction_date"]
    EMBEDDING_MODEL_NAME = "all-MiniLM-L6-v2"

    def __init__(self, s3_client, repository: Repository):
        """
        Initialize the FileProcessorService.

        Args:
            s3_client: Boto3 S3 client
            repository: Repository for data operations
        """
        self.s3_client = s3_client
        self.repository = repository
        self.embedding_model = SentenceTransformer(self.EMBEDDING_MODEL_NAME)

    def process_event(self, event: Dict[str, Any]) -> Dict[str, Any]:
        logger.info("🔹 **Received SQS Event:**")
        logger.info(json.dumps(event, indent=2))

        processed_count, error_count = 0, 0

        for record in event.get("Records", []):
            result = self._process_record(record)
            if result["success"]:
                processed_count += 1
            else:
                error_count += 1

        return {
            "statusCode": 200,
            "body": json.dumps({
                "message": "Lambda processing complete",
                "processed_files": processed_count,
                "errors": error_count
            })
        }

    def _process_record(self, record: Dict[str, Any]) -> Dict[str, Any]:
        local_file_path = None
        try:
            sqs_body = json.loads(record["body"])
            s3_event = sqs_body["Records"][0]
            bucket_name = s3_event["s3"]["bucket"]["name"]
            object_key = s3_event["s3"]["object"]["key"]

            logger.info(f"Processing file from Bucket: {bucket_name}, Key: {object_key}")

            parts = object_key.split("/")
            if len(parts) < 4:
                logger.warning(f"Invalid file path structure: {object_key}")
                return {"success": False, "error": "Invalid file path structure"}

            region, subscription, business_id, file_name = parts[:4]

            if not object_key.lower().endswith('.csv'):
                logger.warning(f"Skipping non-CSV file: {object_key}")
                return {"success": True, "skipped": True}

            local_file_path = f"/tmp/{os.path.basename(object_key)}"
            self.s3_client.download_file(bucket_name, object_key, local_file_path)
            logger.info(f"📥 Downloaded file to: {local_file_path}")

            self._process_csv_file(local_file_path)

            s3_path = f"s3://{bucket_name}/{object_key}"
            self.repository.save_metadata(business_id, file_name, region, subscription, "Processed", s3_path)

            return {"success": True}

        except Exception as e:
            logger.error(f"Error processing record: {str(e)}", exc_info=True)
            return {"success": False, "error": str(e)}

        finally:
            if local_file_path and os.path.exists(local_file_path):
                try:
                    os.remove(local_file_path)
                    logger.info(f"Cleaned up temporary file: {local_file_path}")
                except Exception as e:
                    logger.warning(f"Failed to clean up file {local_file_path}: {str(e)}")

    def _process_csv_file(self, file_path: str) -> None:
        try:
            with open(file_path, encoding="utf-8") as csvfile:
                reader = csv.reader(csvfile)
                logger.info("📊 First 5 lines of CSV:")
                for i, row in enumerate(reader):
                    logger.info(f"Row {i + 1}: {row}")
                    if i == 4:
                        break
        except UnicodeDecodeError:
            logger.warning("UTF-8 decoding failed, retrying with ISO-8859-1 encoding")
            with open(file_path, encoding="ISO-8859-1") as csvfile:
                reader = csv.reader(csvfile)
                logger.info("📊 First 5 lines of CSV (ISO-8859-1):")
                for i, row in enumerate(reader):
                    logger.info(f"Row {i + 1}: {row}")
                    if i == 4:
                        break

    def standardize_headers(self, headers: List[str]) -> Dict[str, str]:
        header_embeddings = self.embedding_model.encode(headers, convert_to_tensor=True)
        standard_embeddings = self.embedding_model.encode(self.STANDARD_COLUMNS, convert_to_tensor=True)

        mapping = {}
        for i, header in enumerate(headers):
            similarities = util.pytorch_cos_sim(header_embeddings[i], standard_embeddings)
            best_match_idx = similarities.argmax().item()
            mapping[header] = self.STANDARD_COLUMNS[best_match_idx]

        return mapping

    def standardize_headers_gpt(self, headers: List[str]) -> Dict[str, Any]:
        openai.api_key = "your_api_key"

        prompt = f"""
        Map these CSV headers: {headers} 
        To these standard columns: {self.STANDARD_COLUMNS}
        Provide a JSON mapping from original headers to standard columns.
        """

        response = openai.ChatCompletion.create(
            model="gpt-4",
            messages=[{"role": "user", "content": prompt}]
        )

        return json.loads(response['choices'][0]['message']['content'])

    def standardize_headers_with_confidence(self, headers: List[str], threshold: float = 0.75
                                           ) -> Tuple[Dict[str, Dict[str, Any]], List[Dict[str, Any]]]:
        header_embeddings = self.embedding_model.encode(headers, convert_to_tensor=True)
        standard_embeddings = self.embedding_model.encode(self.STANDARD_COLUMNS, convert_to_tensor=True)

        mappings, flagged = {}, []
        for i, header in enumerate(headers):
            similarities = util.pytorch_cos_sim(header_embeddings[i], standard_embeddings)
            best_match_idx = similarities.argmax().item()
            confidence = similarities[0][best_match_idx].item()

            mappings[header] = {
                "standard_name": self.STANDARD_COLUMNS[best_match_idx],
                "confidence": confidence
            }

            if confidence < threshold:
                flagged.append({
                    "original": header,
                    "suggested": self.STANDARD_COLUMNS[best_match_idx],
                    "confidence": confidence
                })

        return mappings, flagged

    def rename_csv_headers_with_confidence(self, file_path: str, output_path: str, threshold: float = 0.75
                                          ) -> List[Dict[str, Any]]:
        df = pd.read_csv(file_path)
        original_headers = df.columns.tolist()

        mappings, flagged_mappings = self.standardize_headers_with_confidence(original_headers, threshold)

        confirmed_mappings = {
            orig: info["standard_name"]
            for orig, info in mappings.items() if info["confidence"] >= threshold
        }

        df.rename(columns=confirmed_mappings, inplace=True)
        df.to_csv(output_path, index=False)

        logger.info(f"✅ CSV saved with standardized headers: {output_path}")

        if flagged_mappings:
            logger.warning("⚠️ Low confidence mappings require review:")
            logger.warning(json.dumps(flagged_mappings, indent=2))

        return flagged_mappings