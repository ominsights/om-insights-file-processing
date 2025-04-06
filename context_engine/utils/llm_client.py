# context_engine/utils/llm_client.py

import json
from your_bedrock_client import bedrock_claude_call  # Your internal wrapper

def classify_intent(query: str) -> dict:
    prompt = f"""
    You are an AI assistant. Classify the user's query into:
    - one business intent: trend_analysis, cost_analysis, comparison, forecast, summary
    - one data_type: Sales, Inventory, Marketing, Finance, Customer

    Query: "{query}"

    Respond in JSON format like:
    {{
        "intent": "...",
        "data_type": "..."
    }}
    """
    response = bedrock_claude_call(prompt)
    return json.loads(response)