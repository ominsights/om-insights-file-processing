# file_processor/adapters/aoss_adapter.py

class AOSSAdapter:
    def __init__(self, aoss_client, config, logger):
        self.client = aoss_client
        self.config = config
        self.logger = logger

    def describe_collections(self):
        return self.client.list_collections()

    def search(self, collection_id, query):
        # Example placeholder, depending on AOSS usage
        pass