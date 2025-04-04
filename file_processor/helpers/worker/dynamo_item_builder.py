from datetime import datetime
from file_processor.model.sales_record_dto import SalesRecordDTO

class DynamoItemBuilder:
    @staticmethod
    def sales_builder(record, business_id, business_region, subscription_type, status="pending"):
        dto = SalesRecordDTO(
            business_id=business_id,
            upload_timestamp=datetime.now().isoformat(),
            business_region=business_region,
            subscription_type=subscription_type,
            product=record.get("Product", "N/A"),
            customer_id=record.get("Customer ID", "N/A"),
            price=float(record.get("Price", 0.0)),
            payment_method=record.get("Payment Method", "N/A"),
            quantity=int(record.get("Quantity", 0)),
            total_sales=float(record.get("Total Sales", 0.0)),
            date=record.get("Date", "N/A"),
            status=status
        )
        return dto.to_dynamodb_item()
