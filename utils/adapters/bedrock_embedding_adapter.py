import boto3
import json
from typing import List

class BedrockEmbeddingAdapter:
    """
    Embeds each text individually via Titan (one call per chunk).
    Titan does not support inputText as a list — only single strings.
    """

    def __init__(self, model_id: str = "amazon.titan-embed-text-v1", region: str = "us-east-1"):
        self.model_id = model_id
        self.client = boto3.client("bedrock-runtime", region_name=region)

    def embed_batch(self, input_texts: List[str]) -> List[List[float]]:
        """
        Sends one text per Titan request (serially). Titan does not support batch input.

        Args:
            input_texts (List[str]): List of text chunks.

        Returns:
            List[List[float]]: Titan embedding per chunk.
        """
        embeddings = []

        for text in input_texts:
            payload = {
                "inputText": text
            }

            response = self.client.invoke_model(
                modelId=self.model_id,
                body=json.dumps(payload),
                accept="application/json",
                contentType="application/json"
            )

            body = json.loads(response["body"].read().decode("utf-8"))
            embedding = body.get("embedding")

            if not embedding:
                raise ValueError("Titan response missing 'embedding' key.")

            embeddings.append(embedding)

        return embeddings