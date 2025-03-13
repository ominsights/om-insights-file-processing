import logging
import os
import re
import numpy as np
import pandas as pd
from fuzzywuzzy import fuzz
from sklearn.metrics.pairwise import cosine_similarity
from sentence_transformers import SentenceTransformer

EFS_MODEL_DIR = "/mnt/efs/models"
MODEL_NAME = "all-MiniLM-L6-v2"
MODEL_PATH = os.path.join(EFS_MODEL_DIR, MODEL_NAME)
LOCAL_MODEL = "all-MiniLM-L6-v2"

def ensure_model_downloaded():
    """Ensure the model exists in EFS with all necessary files."""

    def model_files_exist(model_path):
        """Check if essential model files exist in the directory."""
        required_files = {"pytorch_model.bin", "model.safetensors", "tf_model.h5", "model.ckpt.index",
                          "flax_model.msgpack"}
        existing_files = set(os.listdir(model_path))
        return bool(required_files & existing_files)
    # Check if model exists and has required files
    if os.path.exists(MODEL_PATH) and model_files_exist(MODEL_PATH):
        try:
            efs_files = os.listdir(EFS_MODEL_DIR)
            model_files = os.listdir(MODEL_PATH)
            print(f"✅ Model is already in EFS: {MODEL_PATH}")
            print(f"📂 Files in EFS directory ({EFS_MODEL_DIR}): {efs_files}")
            print(f"📂 Files in Model directory ({MODEL_PATH}): {model_files}")
            return {"efs_files": efs_files, "model_files": model_files}
        except Exception as e:
            print(f"❌ Error listing files: {str(e)}")
            return {"error": str(e)}
    else:
        print("⚠️ Model not found or incomplete in EFS. Re-downloading...")
        # Ensure directory exists and clear any incomplete downloads
        if os.path.exists(MODEL_PATH):
            os.system(f"rm -rf {MODEL_PATH}")  # Remove incomplete model
        os.makedirs(MODEL_PATH, exist_ok=True)
        # Download and save the model
        model = SentenceTransformer(MODEL_NAME)
        model.save(MODEL_PATH)
        print(f"✅ Model downloaded & saved to: {MODEL_PATH}")
        # Verify and list files after download
        efs_files = os.listdir(EFS_MODEL_DIR)
        model_files = os.listdir(MODEL_PATH)
        print(f"📂 Files in EFS directory after download: {efs_files}")
        print(f"📂 Files in Model directory after download: {model_files}")

_model = None  # Lazy-loaded model variable
def get_embedding_model():
    """Lazy-loads the model (supports AWS Lambda & Local)."""
    global _model
    if _model is None:
        if os.getenv("AWS_LAMBDA_FUNCTION_NAME"):
            if os.path.exists(MODEL_PATH):
                print(f"✅ Loading model from EFS {MODEL_PATH}")
                _model = SentenceTransformer(MODEL_PATH)  # ✅ Load from EFS
            else:
                raise FileNotFoundError(f"❌ Model not found at {MODEL_PATH}! Ensure it's downloaded.")
        else:
            # ✅ Running locally (fallback to local path)
            print(f"✅ Running locally, loading model from {LOCAL_MODEL}")
            _model = SentenceTransformer(LOCAL_MODEL)  # ✅ Load locally
    return _model

# ✅ Standard Schemas for Different Data Types (Sales, Inventory, etc.)
STANDARD_SCHEMAS = {
    "sales": {
        "product_id": ["product", "sku", "item id", "product code"],
        "customer_id": ["customer", "buyer", "client id"],
        "amount": ["amount", "total sales", "invoice amount", "price"],
        "date": ["date", "purchase date", "order date"],
        "order_id": ["order id", "invoice no", "reference number"],
        "category": ["category", "department", "product category"],
        "quantity": ["quantity", "units sold", "qty"],
        "payment_method": ["payment method", "transaction method"]
    },
    "inventory": {
        "product_id": ["sku", "product id", "stock item"],
        "stock_level": ["stock", "quantity", "available stock"],
        "reorder_threshold": ["minimum stock", "restock level"],
        "last_updated": ["date updated", "last modified"],
        "supplier": ["supplier name", "vendor"]
    },
    "marketing": {
        "campaign_id": ["campaign", "ad id"],
        "ad_spend": ["budget", "total spend"],
        "clicks": ["ad clicks", "impressions"],
        "conversion_rate": ["conversion", "lead to sale rate"]
    }
}

# ✅ Rule-Based Mappings (Fast Lookup for Common Cases)
RULE_BASED_MAPPINGS = {
    "product": "product_id",
    "price": "amount",
    "total sales": "amount",
    "amt": "amount",
    "date": "date",
    "category": "category",
    "payment": "payment_method",
    "qty": "quantity",
    "quantity": "quantity",
    "bill no": "order_id"
}


class AIEmbeddings:
    """Enhanced AI-based column standardization utility."""

    @staticmethod
    def get_embedding(text: str) -> np.ndarray:
        """Generates embeddings for a given column name."""
        model = get_embedding_model()
        return model.encode(text, convert_to_numpy=True)

    @staticmethod
    def guess_column_type(sample_values) -> str:
        """Guesses column type (numeric, date, text) based on sample values."""
        numeric_count = 0
        date_count = 0
        total_count = len(sample_values)

        for val in sample_values:
            if val is None or (isinstance(val, float) and np.isnan(val)):
                continue
            try:
                float(str(val).replace(",", ""))
                numeric_count += 1
            except ValueError:
                pass
            if isinstance(val, str) and re.search(r"\d{4}-\d{2}-\d{2}|\d{2}/\d{2}/\d{4}", val):
                date_count += 1

        if numeric_count > 0.7 * total_count:
            return "numeric"
        elif date_count > 0.7 * total_count:
            return "date"
        else:
            return "text"

    @staticmethod
    def fuzzy_match(col_name: str, candidates: list, threshold: int = 80) -> str:
        """Finds closest fuzzy match for a column."""
        best_match = None
        best_score = 0
        for candidate in candidates:
            score = fuzz.partial_ratio(col_name.lower(), candidate.lower())
            if score > best_score:
                best_score = score
                best_match = candidate
        return best_match if best_score >= threshold else None

    @staticmethod
    def standardize_columns(column_names: list, logger: logging.Logger, schema_type: str) -> list:
        """
        Maps incoming CSV column names to a standardized schema.

        Args:
            column_names (list): List of raw column names.
            logger (Logger): Python logger for logs/warnings.
            schema_type (str): Schema type (e.g., 'sales', 'inventory', 'marketing').

        Returns:
            list: List of standardized column names.
        """
        logger.info(f"🔄 Standardizing columns using schema: {schema_type}")

        # ✅ Get the relevant schema
        schema_mapping = STANDARD_SCHEMAS.get(schema_type, {})
        schema_variants = []
        variant_to_key = {}

        for key, variants in schema_mapping.items():
            for var in variants:
                schema_variants.append(var)
                variant_to_key[var] = key

        schema_embeddings = np.array([AIEmbeddings.get_embedding(v) for v in schema_variants])

        standardized_columns = []
        for col in column_names:
            col_lower = col.strip().lower()

            # ✅ Fast Rule-Based Matching
            mapped_name = RULE_BASED_MAPPINGS.get(col_lower)

            # ✅ AI Embeddings Matching (If No Rule-Based Match)
            if not mapped_name:
                col_embedding = AIEmbeddings.get_embedding(col_lower)
                similarities = cosine_similarity([col_embedding], schema_embeddings)[0]
                best_index = similarities.argmax()
                best_score = similarities[best_index]

                if best_score > 0.7:
                    best_match = schema_variants[best_index]
                    mapped_name = variant_to_key.get(best_match)

            # ✅ Fuzzy Matching (If AI Confidence is Low)
            if not mapped_name:
                fuzzy_best = AIEmbeddings.fuzzy_match(col_lower, schema_variants, threshold=80)
                if fuzzy_best:
                    mapped_name = variant_to_key.get(fuzzy_best)

            # ✅ Handle Unmapped Columns
            if not mapped_name:
                mapped_name = f"unmapped_{col}"
                logger.warning(f"⚠️ Column '{col}' could not be mapped. Assigning '{mapped_name}'.")

            standardized_columns.append(mapped_name)

        logger.info(f"✅ Standardized columns: {standardized_columns}")
        return standardized_columns