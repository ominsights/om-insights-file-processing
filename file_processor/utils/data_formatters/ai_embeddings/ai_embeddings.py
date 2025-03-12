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
    """Lazy loads the embedding model from EFS in Lambda or locally from a normal path."""
    global _model
    if _model is None:
        if os.getenv("AWS_LAMBDA_FUNCTION_NAME"):
            # ✅ Running in AWS Lambda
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


# --------------------------------------------------
# Example expansions of synonyms for Indian SMBs:
# --------------------------------------------------
STANDARD_SALES_SCHEMA = {
    "product_id": [
        "product", "product name", "product identifier", "sku", "item id",
        "product code", "item code"
    ],
    "customer_id": [
        "customer", "customer id", "client id", "buyer id", "user id"
    ],
    "amount": [
        "amount", "total sales", "invoice amount", "price", "cost", "amt",
        "bill amount", "billed amt", "paisa"
    ],
    "date": [
        "date", "transaction date", "purchase date", "order date", "sale date",
        "bill date", "tarikh"
    ],
    "order_id": [
        "order id", "invoice number", "reference number", "bill no", "bill number"
    ],
    "category": [
        "category", "product category", "item category", "department", "type"
    ],
    "quantity": [
        "quantity", "number of items", "quantity sold", "units", "qty", "quant."
    ],
    "payment_method": [
        "payment method", "payment type", "transaction method", "cash/card", "mode of payment"
    ]
}

RULE_BASED_MAPPINGS = {
    "product": "product_id",
    "price": "amount",
    "total sales": "amount",
    "amt": "amount",
    "bill amount": "amount",
    "date": "date",
    "category": "category",
    "payment": "payment_method",
    "qty": "quantity",
    "quantity": "quantity",
    "bill no": "order_id"
}


class AIEmbeddings:
    """
    Enhanced AI + rule-based + fuzzy-matching approach for
    robust column standardization across diverse data sources.
    """

    # ----------------------------------------------
    # 1. Basic Embedding Retrieval
    # ----------------------------------------------
    @staticmethod
    def get_embedding(text: str) -> np.ndarray:
        model = get_embedding_model()  # ✅ Uses lazy-loaded model
        return model.encode(text, convert_to_numpy=True)

    # ----------------------------------------------
    # 2. Optional Helper: Guess Column Data Type
    #    from Sample Data (simple approach)
    # ----------------------------------------------
    @staticmethod
    def guess_column_type(sample_values) -> str:
        """
        Given a list/Series of sample cell values, try to infer the column type.
        Returns one of: ["numeric", "date", "text", "mixed"].
        """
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

            date_pattern = r"\d{4}-\d{2}-\d{2}|\d{2}/\d{2}/\d{4}|\d{4}/\d{2}/\d{2}"
            if isinstance(val, str) and re.search(date_pattern, val):
                date_count += 1

        if numeric_count > 0.7 * total_count:
            return "numeric"
        elif date_count > 0.7 * total_count:
            return "date"
        else:
            return "text"

    # ----------------------------------------------
    # 3. Fuzzy Matching Fallback
    # ----------------------------------------------
    @staticmethod
    def fuzzy_match(col_lower: str, candidates: list, threshold: int = 80) -> str:
        best_match = None
        best_score = 0
        for candidate in candidates:
            score = fuzz.partial_ratio(col_lower, candidate.lower())
            if score > best_score:
                best_score = score
                best_match = candidate

        if best_score >= threshold:
            return best_match
        return None

    # ----------------------------------------------
    # 4. Main Standardization Method
    # ----------------------------------------------
    @staticmethod
    def standardize_columns(
        column_names: list,
        logger: logging.Logger,
        sample_data: pd.DataFrame = None,
        confidence_threshold: float = 0.70
    ) -> list:
        """
        Maps incoming CSV column names to standardized schema using:
         1. Regex/Rule-based matching
         2. AI embeddings (top-N approach)
         3. Fuzzy matching fallback
         4. Optional data-type profiling if sample_data is provided

        Args:
            column_names (list): List of raw column names.
            logger (Logger): Python logger for logs/warnings.
            sample_data (pd.DataFrame): Optional data to guess column types.
                Must have same headers as column_names.
            confidence_threshold (float): Base threshold for AI match.

        Returns:
            list: List of standardized column names.
        """
        logger.info(f"🔄 Generating embeddings using {MODEL_PATH} for column standardization...")

        # ------------------------------------------------
        # Flatten the synonyms from the STANDARD_SALES_SCHEMA
        # ------------------------------------------------
        schema_variants = []
        variant_to_key = {}

        for key, variants in STANDARD_SALES_SCHEMA.items():
            for var in variants:
                schema_variants.append(var)
                variant_to_key[var] = key

        schema_embeddings = np.array([AIEmbeddings.get_embedding(v) for v in schema_variants])

        standardized_columns = []

        for col in column_names:
            col_lower = col.strip().lower()

            if col_lower in RULE_BASED_MAPPINGS:
                mapped_name = RULE_BASED_MAPPINGS[col_lower]
            else:
                mapped_name = None

            if not mapped_name:
                col_embedding = AIEmbeddings.get_embedding(col_lower)
                similarities = cosine_similarity([col_embedding], schema_embeddings)[0]

                top_n = 3
                best_indices = similarities.argsort()[::-1][:top_n]

                top_1_score = similarities[best_indices[0]]
                top_2_score = similarities[best_indices[1]] if len(best_indices) > 1 else -1

                if (top_1_score > confidence_threshold) and ((top_1_score - top_2_score) > 0.10):
                    best_match_variant = schema_variants[best_indices[0]]
                    mapped_name = variant_to_key[best_match_variant]
                else:
                    mapped_name = None

            if not mapped_name:
                fuzzy_best = AIEmbeddings.fuzzy_match(col_lower, schema_variants, threshold=80)
                if fuzzy_best:
                    mapped_name = variant_to_key[fuzzy_best]

            if not mapped_name:
                mapped_name = f"unmapped_{col}"
                logger.warning(f"⚠️ Column '{col}' could not be mapped confidently. Assigning '{mapped_name}'.")

            standardized_columns.append(mapped_name)

        logger.info(f"✅ Final standardized columns: {standardized_columns}")
        return standardized_columns