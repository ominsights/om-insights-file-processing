# file_processor/repository/dynamodb/abc_dynamo_repository.py

from abc import ABC, abstractmethod
from typing import List, Dict

class DynamoRepository(ABC):
    """
    Abstract base class defining core DynamoDB interactions.
    """

    @abstractmethod
    def ensure_table_exists(
            self,
            table_name: str,
            primary_key: str,
            sort_key: str,
            gsi_definitions: list[dict] = None,
    ):
        """Check or create the DynamoDB table if it doesn't exist."""
        pass

    @abstractmethod
    def put_item(self, table_name: str, item: Dict) -> None:
        """Insert a single item into DynamoDB."""
        pass

    @abstractmethod
    def batch_write_items(self, table_name: str, batch_items: List[Dict]) -> int:
        """
        Write multiple items to DynamoDB in batch.
        Returns number of failed items.
        """
        pass

    @abstractmethod
    def update_metadata_status(self, business_id: str, event_time: str, new_status: str, table_name: str):
        """Update the `status` attribute for an item in DynamoDB."""
        pass

    @abstractmethod
    def get_item_by_session_id(self, session_id, table_name: str) -> Dict:
        """
        Retrieve an item from the DynamoDB table based on a session ID.
        """
        pass

    def upsert_item(self, session_id: str, item: Dict, table_name):
        """
        Upsert (insert or update) an item in the DynamoDB table.
        """
        pass
