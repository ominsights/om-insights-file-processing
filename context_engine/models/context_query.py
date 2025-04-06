"""
Standardized input model representing a user's query and metadata.
"""

from pydantic import BaseModel

class ContextQuery(BaseModel):
    business_id: str
    query: str
    region: str
    data_type: str  # 👈 NEW field for sales/inventory/marketing etc.