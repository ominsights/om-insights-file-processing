"""
PromptBuilder converts a list of context chunks into a structured prompt
to be sent to the LLM (e.g., Bedrock, OpenAI).
"""

from context_engine.models.context_chunk import ContextChunk
from typing import List

class PromptBuilder:
    def build(self, chunks: List[ContextChunk]) -> str:
        """
        Builds the final prompt string from context chunks.

        Args:
            chunks: A list of ranked, fused context chunks

        Returns:
            A string formatted as an LLM-ready prompt.
        """
        # TODO: Concatenate chunks, format as string, inject into template
        raise NotImplementedError