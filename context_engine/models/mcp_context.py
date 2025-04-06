from pydantic import BaseModel
from typing import List, Dict, Optional

class MCPContext(BaseModel):
    session_id: str
    business_id: str
    user_id: str
    query: str
    data_type: Optional[Dict] = None
    intent: Optional[str] = None
    entities: List[str] = []
    history: List[Dict] = []
    retrieval_ids: List[str] = []
    retrieved_data: List[Dict] = []
    slim_summary: Optional[str] = None
    debug_mode: bool = False