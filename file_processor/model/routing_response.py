# file_processor/model/routing_response.py

from typing import Optional
from pydantic import BaseModel

class RoutingResponse(BaseModel):
    status: str
    message: Optional[str] = None
    context: Optional[str] = None
    s3_key: Optional[str] = None
    metadata: Optional[dict] = None
