"""
Standardized input model representing a user's query and metadata.
"""
from typing import Optional

from pydantic import BaseModel
from pydantic.dataclasses import dataclass


class ContextQuery(BaseModel):
    business_id: str
    query: str
    region: str
    data_type: str  # 👈 NEW field for sales/inventory/marketing etc.

@dataclass
class OmQueryEvent:
    business_id: str
    session_id: str
    user_id: str
    query: str
    data_type: Optional[str]
    timestamp: str
    chatbox_id: Optional[str] = None
    language: Optional[str] = "en"
    region: Optional[str] = None
    source: Optional[str] = "web"
    subscription_type: Optional[str] = "basic"
    debug_mode: bool = False