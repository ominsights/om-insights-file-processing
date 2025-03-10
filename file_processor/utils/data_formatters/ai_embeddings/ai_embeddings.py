from sentence_transformers import SentenceTransformer
from sklearn.metrics.pairwise import cosine_similarity
import numpy as np

# ✅ Load lightweight model only once
MODEL_NAME = "all-MiniLM-L6-v2"
model = SentenceTransformer(MODEL_NAME)

STANDARD_SALES_SCHEMA = {
    "product_id": "Product identifier, product code, SKU, item ID",
    "customer_id": "Customer identifier, client ID, buyer ID",
    "amount": "Transaction total price, total sales, invoice amount, price",
    "date": "Transaction date, purchase date, order date",
    "order_id": "Unique order identifier, invoice number",
    "category": "Product category, item category, department",
    "quantity": "Number of items sold, quantity sold, qty",
    "payment_method": "Payment type used, transaction method, card/cash"
}

class AIEmbeddings:
    """Uses lightweight AI model to standardize column names dynamically."""

    @staticmethod
    def get_embedding(text):
        """Generate text embedding using the local transformer model, improving matching for short column names."""
        text = text.replace("_", " ")  # Replace underscores for better context
        return model.encode(f"Column name: {text}", convert_to_numpy=True)

    @staticmethod
    def standardize_columns(column_names: list, logger):
        """
        Maps incoming CSV column names to standardized schema using AI embeddings.

        Args:
            column_names (list): List of raw column names from the CSV.
            logger (Logger): Logger instance.

        Returns:
            list: Standardized column names.
        """
        logger.info(f"🔄 Generating embeddings using {MODEL_NAME} for column standardization...")

        standard_schema_keys = list(STANDARD_SALES_SCHEMA.keys())
        standard_schema_descriptions = list(STANDARD_SALES_SCHEMA.values())

        # ✅ Generate embeddings for the standard schema
        schema_embeddings = np.array([AIEmbeddings.get_embedding(desc) for desc in standard_schema_descriptions])

        standardized_columns = []
        for col in column_names:
            col_embedding = AIEmbeddings.get_embedding(col)  # Get AI embedding for the raw column name
            similarities = cosine_similarity([col_embedding], schema_embeddings)[0]  # Compare with schema
            best_match_index = np.argmax(similarities)

            # ✅ If similarity is high, use the mapped name; otherwise, log it
            if similarities[best_match_index] > 0.85:
                mapped_name = standard_schema_keys[best_match_index]
            else:
                mapped_name = f"unmapped_{col}"
                logger.warning(f"⚠️ Column '{col}' could not be mapped confidently. Assigning '{mapped_name}'.")

            standardized_columns.append(mapped_name)

        logger.info(f"✅ Standardized columns: {standardized_columns}")
        return list(standardized_columns)