"""
Holds prompt templates and formatting rules for final LLM context.
"""

class PromptConfig:
    DEFAULT_TEMPLATE: str = "Given the following context:\n\n{context}\n\nAnswer the question:"
    PREFIX: str = "CONTEXT BLOCK:\n"
    SEPARATOR: str = "\n---\n"