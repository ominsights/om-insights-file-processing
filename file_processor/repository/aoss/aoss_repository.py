from abc import ABC, abstractmethod

class AOSSRepository(ABC):
    def __init__(self, aoss_client, config):
        """Initialize the repository with a AOSS client."""
        self.aoss_client = aoss_client
        self.config = config

    @abstractmethod
    def index_unstructured_data(self, processed_data):
        pass

    @abstractmethod
    def describe_collections(self):
        pass

    @abstractmethod
    def search(self, collection_id, query):
        pass