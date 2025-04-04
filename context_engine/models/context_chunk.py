"""
The core data unit retrieved by any retriever.
Represents a single block of relevant context text.
"""

from pydantic import BaseModel

class ContextChunk(BaseModel):
    source: str           # e.g., 'structured', 'unstructured', 'memory', etc.
    content: str          # The actual chunk of text
    score: float = 0.0    # Relevance score (optional)