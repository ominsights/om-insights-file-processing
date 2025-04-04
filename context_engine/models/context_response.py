"""
Final response object returned by the context engine.
Contains summary (optional) and the list of context chunks used.
"""

from pydantic import BaseModel
from typing import List
from context_engine.models.context_chunk import ContextChunk

class ContextResponse(BaseModel):
    summary: str
    chunks: List[ContextChunk]