"""
Lambda entrypoint for the Context Engine.
Receives API Gateway/event input, invokes the context engine service,
and returns a structured JSON response.
"""

from src.container import get_context_engine_service

def main(event, context):
    engine = get_context_engine_service()

    query = event.get("query")
    business_id = event.get("business_id")
    region = event.get("region")

    result = engine.run(query=query, business_id=business_id, region=region)

    return {
        "statusCode": 200,
        "body": result.model_dump_json()
    }