# file_processor/model/file_metadata_dto.py
from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field



#TODO: change it to pydantic object

class FileMetadataDTO(BaseModel):
    company: str
    event_time: str  # ISO format
    data_type: str
    business_region: str
    subscription: str
    file_name: str
    file_size: int
    file_format: str
    s3_key: str
    bucket: str
    status: str

    def to_dynamodb_item(self) -> dict:
        return {
            "business_id": {"S": self.company},
            "upload_timestamp": {"S": self.event_time},
            "data_type": {"S": self.data_type},
            "business_region": {"S": self.business_region},
            "subscription": {"S": self.subscription},
            "file_name": {"S": self.file_name},
            "file_size": {"N": str(self.file_size)},
            "file_format": {"S": self.file_format},
            "s3_key": {"S": self.s3_key},
            "bucket": {"S": self.bucket},
            "status": {"S": self.status}
        }

class ProcessingContext(BaseModel):
    bucket_name: str = Field(..., alias='bucket')
    file_key: str = Field(..., alias='s3_key')
    event_time: datetime
    file_format: str
    data_type: str
    business_id: str = Field(..., alias='company')
    business_region: str
    subscription_type: str = Field(..., alias='subscription')
    status: str

    class Config:
        allow_population_by_field_name = True