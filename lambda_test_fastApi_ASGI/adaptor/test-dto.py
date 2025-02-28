from pydantic import BaseModel, ValidationError

# Define a Pydantic model for your data
class DataModel(BaseModel):
    name: str
    age: int
    email: str