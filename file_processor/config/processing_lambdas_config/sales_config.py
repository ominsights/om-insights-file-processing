SALES_SCHEMA = {
    "product_id": ["product", "sku", "item id", "product code"],
    "customer_id": ["customer", "buyer", "client id"],
    "amount": ["amount", "total sales", "invoice amount", "price"],
    "date": ["date", "purchase date", "order date"],
    "order_id": ["order id", "invoice no", "reference number"],
    "category": ["category", "department", "product category"],
    "quantity": ["quantity", "units sold", "qty"],
    "payment_method": ["payment method", "transaction method"]
}

RULE_BASED_MAPPINGS = {
    "product": "product_id",
    "price": "amount",
    "total sales": "amount",
    "amt": "amount",
    "date": "date",
    "category": "category",
    "payment": "payment_method",
    "qty": "quantity",
    "quantity": "quantity",
    "bill no": "order_id"
}

AOSS_INDEXES = ["sales_template_v1.json", "inventory_template_v1.json"]
