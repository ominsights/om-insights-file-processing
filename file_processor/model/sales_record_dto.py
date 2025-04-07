# file_processor/model/sales_record_dynamo_dto.py

from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field

#TODO: change to pydantic object
class SalesRecordDTO(BaseModel):
    business_id: str
    upload_timestamp: str
    business_region: str
    subscription_type: str
    product: str
    customer_id: str
    price: float
    payment_method: str
    quantity: int
    total_sales: float
    date: str
    status: str

    def to_dynamodb_item(self) -> dict:
        return {
            "business_id": {"S": self.business_id},
            "upload_timestamp": {"S": self.upload_timestamp},
            "business_region": {"S": self.business_region},
            "subscription_type": {"S": self.subscription_type},
            "Product": {"S": self.product},
            "Customer_ID": {"S": self.customer_id},
            "Price": {"N": str(self.price)},
            "Payment_Method": {"S": self.payment_method},
            "Quantity": {"N": str(self.quantity)},
            "Total_Sales": {"N": str(self.total_sales)},
            "Date": {"S": self.date},
            "status": {"S": self.status}
        }
