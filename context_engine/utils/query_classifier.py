# context_engine/utils/query_classifier.py

from typing import Tuple
from context_engine.utils.llm_client import classify_intent  # Shared Bedrock client


def infer_intent_and_data_type(query: str) -> Tuple[str, str]:
    # Step 1: Rule-based quick classifier
    query_lower = query.lower()

    if "sales" in query_lower:
        data_type = "Sales"
    elif "inventory" in query_lower:
        data_type = "Inventory"
    else:
        data_type = None

    if "increase" in query_lower or "higher" in query_lower:
        intent = "cost_analysis"
    elif "compare" in query_lower:
        intent = "comparison"
    else:
        intent = None

    # Step 2: Fallback to LLM classification (Bedrock)
    if not intent or not data_type:
        result = classify_intent(query)
        intent = intent or result.get("intent")
        data_type = data_type or result.get("data_type")

    return intent, data_type