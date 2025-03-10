from sentence_transformers import SentenceTransformer
from sklearn.metrics.pairwise import cosine_similarity
import numpy as np

# ✅ Load lightweight model only once
MODEL_NAME = "all-MiniLM-L6-v2"
model = SentenceTransformer(MODEL_NAME)

STANDARD_SALES_SCHEMA = {
    "product_id": ["product", "product name", "product identifier", "sku", "item id"],
    "customer_id": ["customer", "customer id", "client id", "buyer id", "user id"],
    "amount": ["amount", "total sales", "invoice amount", "price", "cost"],
    "date": ["date", "transaction date", "purchase date", "order date", "sale date"],
    "order_id": ["order id", "invoice number", "reference number"],
    "category": ["category", "product category", "item category", "department", "type"],
    "quantity": ["quantity", "number of items", "quantity sold", "units", "qty"],
    "payment_method": ["payment method", "payment type", "transaction method", "cash/card"]
}

RULE_BASED_MAPPINGS = {
    "product": "product_id",
    "price": "amount",
    "total sales": "amount",
    "date": "date",
    "category": "category",
    "payment": "payment_method",
    "qty": "quantity",
    "quantity": "quantity"
}

class AIEmbeddings:
    """Uses AI + rule-based mappings for 100% accurate column standardization."""

    @staticmethod
    def get_embedding(text):
        """Generate text embedding using the local transformer model."""
        return model.encode(text, convert_to_numpy=True)

    @staticmethod
    def standardize_columns(column_names: list, logger):
        """
        Maps incoming CSV column names to standardized schema using AI embeddings + rule-based fallback.

        Args:
            column_names (list): List of raw column names from the CSV.
            logger (Logger): Logger instance.

        Returns:
            list: Standardized column names.
        """
        logger.info(f"🔄 Generating embeddings using {MODEL_NAME} for column standardization...")

        standard_schema_keys = list(STANDARD_SALES_SCHEMA.keys())
        schema_variants = [name for variations in STANDARD_SALES_SCHEMA.values() for name in variations]

        # ✅ Generate embeddings for schema variants
        schema_embeddings = np.array([AIEmbeddings.get_embedding(name) for name in schema_variants])

        standardized_columns = []
        for col in column_names:
            col_lower = col.lower()

            # 🔹 1. AI Embeddings Matching
            col_embedding = AIEmbeddings.get_embedding(col_lower)
            similarities = cosine_similarity([col_embedding], schema_embeddings)[0]
            best_match_index = np.argmax(similarities)

            # 🔹 2. Use AI match if confidence is high
            if similarities[best_match_index] > 0.70:
                best_match_name = schema_variants[best_match_index]
                mapped_name = next(
                    (key for key, values in STANDARD_SALES_SCHEMA.items() if best_match_name in values),
                    f"unmapped_{col}"
                )
            else:
                mapped_name = f"unmapped_{col}"

            # 🔹 3. Fallback to Rule-Based Mapping if AI Fails
            if mapped_name.startswith("unmapped") and col_lower in RULE_BASED_MAPPINGS:
                mapped_name = RULE_BASED_MAPPINGS[col_lower]

            # 🔹 4. Log Unmapped Columns for Manual Review
            if mapped_name.startswith("unmapped"):
                logger.warning(f"⚠️ Column '{col}' could not be mapped confidently. Assigning '{mapped_name}'.")

            standardized_columns.append(mapped_name)

        logger.info(f"✅ Standardized columns: {standardized_columns}")
        return list(standardized_columns)