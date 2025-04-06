"""
Retrieves recent conversation or user memory context.
"""
from context_engine.models.mcp_context import MCPContext
from context_engine.retrievers.base import BaseRetriever
from context_engine.models.context_query import ContextQuery
from context_engine.models.context_chunk import ContextChunk
from typing import List, Optional


class SessionMemoryStore(BaseRetriever):
    def __init__(self, db_client):
        self.db = db_client  # e.g., Mongo, Dynamo
        self.table_name = "session_memory_store"  # e.g., "conversation_memory", "user_memory"

    def load_session_context(self, session_id: str) -> Optional[MCPContext]:
        data = self.db.get_item_by_session_id(session_id, self.table_name)
        if data:
            return MCPContext(**data)
        return None

    def save_context(self, context: MCPContext) -> None:
        self.db.upsert_item(session_id=context.session_id, item=context.dict())

    def retrieve(self, query: ContextQuery) -> List[ContextChunk]:
        # TODO: Load from conversation memory store (e.g., Redis, DynamoDB)
        raise NotImplementedError