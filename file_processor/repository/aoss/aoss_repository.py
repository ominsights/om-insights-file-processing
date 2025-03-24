import requests
import json


class AOSSRepository:

    def __init__(self, aoss_client, config, logger):
        """Initialize the repository with a AOSS client."""
        self.aoss_client = aoss_client
        self.config = config
        self.logger = logger

