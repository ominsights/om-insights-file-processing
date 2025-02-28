from pydantic import BaseModel
from typing import Optional

class ItemBase(BaseModel):
    """Base model for Item with common attributes."""
    name: str
    description: Optional[str] = None
    price: float

class ItemCreate(ItemBase):
    """Model for creating a new Item. Inherits from ItemBase."""
    pass

class Item(ItemBase):
    """Model for a complete Item, including the id. Inherits from ItemBase."""
    id: str

    class Config:
        """Pydantic configuration for the Item model."""
        orm_mode = True