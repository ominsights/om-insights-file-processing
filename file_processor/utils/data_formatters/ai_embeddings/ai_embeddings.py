import numpy as np
from sentence_transformers import SentenceTransformer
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

# --------------------------------------------------
# SentenceTransformer Model
# --------------------------------------------------
MODEL_NAME = "all-MiniLM-L6-v2"
model = SentenceTransformer(MODEL_NAME)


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
        # Heuristics: check how many parse as float vs. date vs. remain strings
        numeric_count = 0
        date_count = 0
        total_count = len(sample_values)

        for val in sample_values:
            if val is None or (isinstance(val, float) and np.isnan(val)):
                continue  # skip empties

            # Try numeric
            try:
                float_val = float(str(val).replace(",", ""))  # remove commas
                numeric_count += 1
            except ValueError:
                pass

            # Try date (very naive check)
            date_pattern = r"\d{4}-\d{2}-\d{2}|\d{2}/\d{2}/\d{4}|\d{4}/\d{2}/\d{2}"
            if isinstance(val, str) and re.search(date_pattern, val):
                date_count += 1

        # Decide which type wins
        # If numeric is majority => numeric
        # If date is majority => date
        # Otherwise => text or mixed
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
        """
        Given a column name and a list of candidates, uses fuzzywuzzy
        to find the best match. If the score is above threshold, return match;
        otherwise return None.
        """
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
        logger.info(f"🔄 Generating embeddings using {MODEL_NAME} for column standardization...")

        # ------------------------------------------------
        # Flatten the synonyms from the STANDARD_SALES_SCHEMA
        # ------------------------------------------------
        schema_variants = []
        variant_to_key = {}  # e.g., "price" -> "amount"

        for key, variants in STANDARD_SALES_SCHEMA.items():
            for var in variants:
                schema_variants.append(var)
                variant_to_key[var] = key

        schema_embeddings = np.array([AIEmbeddings.get_embedding(v) for v in schema_variants])

        standardized_columns = []

        # ------------------------------------------------
        # Iterate over each column
        # ------------------------------------------------
        for col in column_names:
            col_lower = col.strip().lower()

            # Step 0: Quick Rule-Based/Regex pass
            # If there's a direct match in RULE_BASED_MAPPINGS:
            if col_lower in RULE_BASED_MAPPINGS:
                mapped_name = RULE_BASED_MAPPINGS[col_lower]
            else:
                mapped_name = None

            # Step 1: AI Embeddings approach if not matched
            if not mapped_name:
                col_embedding = AIEmbeddings.get_embedding(col_lower)
                similarities = cosine_similarity([col_embedding], schema_embeddings)[0]

                # Get top N matches, e.g., top 3
                top_n = 3
                best_indices = similarities.argsort()[::-1][:top_n]  # sorted descending

                # Determine if top-1 is confidently above threshold
                top_1_score = similarities[best_indices[0]]
                top_2_score = similarities[best_indices[1]] if len(best_indices) > 1 else -1

                # "Dynamic threshold" check - see the gap between top-1 and top-2
                if (top_1_score > confidence_threshold) and ((top_1_score - top_2_score) > 0.10):
                    # If we have a good margin above threshold, accept top-1
                    best_match_variant = schema_variants[best_indices[0]]
                    mapped_name = variant_to_key[best_match_variant]
                else:
                    # If it's not obviously high confidence, we hold off -> None for now
                    mapped_name = None

            # Step 2: Fuzzy Matching if AI not sure
            if not mapped_name:
                # Use fuzzy matching against all synonyms
                fuzzy_best = AIEmbeddings.fuzzy_match(col_lower, schema_variants, threshold=80)
                if fuzzy_best:
                    mapped_name = variant_to_key[fuzzy_best]

            # Step 3: Data-type check if sample_data is provided
            # If still not mapped, we can see if the data type helps
            if not mapped_name and sample_data is not None:
                if col in sample_data.columns:
                    col_values = sample_data[col].dropna().head(50).tolist()
                    guessed_type = AIEmbeddings.guess_column_type(col_values)

                    # Very naive approach: if it's numeric, guess "amount" or "quantity"
                    # if it's date, guess "date"
                    # etc.
                    if guessed_type == "numeric":
                        # We could pick between "amount" or "quantity" based on distribution or synonyms
                        # For simplicity, let's guess "amount" if there are decimals, else "quantity"
                        # You can refine this logic significantly.
                        # We'll do a quick check:
                        any_floats = any("." in str(v) for v in col_values if isinstance(v, str))
                        mapped_name = "amount" if any_floats else "quantity"

                    elif guessed_type == "date":
                        mapped_name = "date"
                    else:
                        # default to "unmapped"
                        mapped_name = None

            # Step 4: If still unmapped after all approaches, label as "unmapped"
            if not mapped_name:
                mapped_name = f"unmapped_{col}"
                logger.warning(f"⚠️ Column '{col}' could not be mapped confidently. Assigning '{mapped_name}'.")

            standardized_columns.append(mapped_name)

        logger.info(f"✅ Final standardized columns: {standardized_columns}")
        return standardized_columns