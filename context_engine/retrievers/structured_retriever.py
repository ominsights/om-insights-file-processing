"""
Retrieves structured business data from DynamoDB.
"""

from context_engine.retrievers.base import BaseRetriever
from context_engine.models.context_query import ContextQuery
from context_engine.models.context_chunk import ContextChunk
from typing import List

from shared_layer.aws.adapters.dynamodb_adapter import DynamoDBAdapter


class StructuredRetriever(BaseRetriever):
    def __init__(self, db_adapter: DynamoDBAdapter, table_mapping: dict):
        self.db = db_adapter
        self.table_mapping = table_mapping

    def retrieve(self, query: ContextQuery) -> List[ContextChunk]:
        data_type = query.data_type
        table_name = self.table_mapping.get(data_type)

        if not table_name:
            raise ValueError(f"Unsupported data_type: {data_type}")

        records = self.db.get_records_by_business_id(
            business_id=query.business_id,
            region=query.region,
            table_name=table_name
        )

        return [
            ContextChunk(
                source=data_type,
                content=str(item),
                score=0.0
            )
            for item in records
        ]