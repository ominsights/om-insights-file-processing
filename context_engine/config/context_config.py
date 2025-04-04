"""
Defines retrieval behavior, chunking limits, and timeout configurations.
"""

class ContextConfig:
    MAX_CHUNKS: int = 10                # Max chunks to fuse
    MAX_CONTEXT_TOKENS: int = 800       # Total token limit for prompt builder
    RETRIEVER_TIMEOUT_SECS: int = 3     # Max time allowed per retriever