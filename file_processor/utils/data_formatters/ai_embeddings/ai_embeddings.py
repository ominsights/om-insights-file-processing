import numpy as np
from sklearn.metrics.pairwise import cosine_similarity
from fuzzywuzzy import fuzz
import logging
import re
import pandas as pd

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

    # Lazy-loaded embedding model
    _embedding_model = None
    MODEL_NAME = "all-MiniLM-L6-v2"

    @classmethod
    def get_embedding_model(cls):
        """Lazily loads the SentenceTransformer model."""
        if cls._embedding_model is None:
            logging.info("🚀 Lazily loading SentenceTransformer embedding model...")
            from sentence_transformers import SentenceTransformer
            cls._embedding_model = SentenceTransformer(cls.MODEL_NAME)
        return cls._embedding_model

    @classmethod
    def get_embedding(cls, text: str) -> np.ndarray:
        model = cls.get_embedding_model()
        return model.encode(text, convert_to_numpy=True)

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

    @classmethod
    def standardize_columns(
        cls,
        column_names: list,
        logger: logging.Logger,
        sample_data: pd.DataFrame = None,
        confidence_threshold: float = 0.70
    ) -> list:
        logger.info(f"🔄 Generating embeddings using {cls.MODEL_NAME} for column standardization...")

        schema_variants = []
        variant_to_key = {}

        for key, variants in STANDARD_SALES_SCHEMA.items():
            for var in variants:
                schema_variants.append(var)
                variant_to_key[var] = key

        schema_embeddings = np.array([cls.get_embedding(v) for v in schema_variants])

        standardized_columns = []

        for col in column_names:
            col_lower = col.strip().lower()

            if col_lower in RULE_BASED_MAPPINGS:
                mapped_name = RULE_BASED_MAPPINGS[col_lower]
            else:
                mapped_name = None

            if not mapped_name:
                col_embedding = cls.get_embedding(col_lower)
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
                fuzzy_best = cls.fuzzy_match(col_lower, schema_variants, threshold=80)
                if fuzzy_best:
                    mapped_name = variant_to_key[fuzzy_best]

            if not mapped_name and sample_data is not None:
                if col in sample_data.columns:
                    col_values = sample_data[col].dropna().head(50).tolist()
                    guessed_type = cls.guess_column_type(col_values)

                    if guessed_type == "numeric":
                        any_floats = any("." in str(v) for v in col_values if isinstance(v, str))
                        mapped_name = "amount" if any_floats else "quantity"

                    elif guessed_type == "date":
                        mapped_name = "date"
                    else:
                        mapped_name = None

            if not mapped_name:
                mapped_name = f"unmapped_{col}"
                logger.warning(f"⚠️ Column '{col}' could not be mapped confidently. Assigning '{mapped_name}'.")

            standardized_columns.append(mapped_name)

        logger.info(f"✅ Final standardized columns: {standardized_columns}")
        return standardized_columns