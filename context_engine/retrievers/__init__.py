# Retriever system for different data sources
# Each retriever fetches relevant context based on its source:
# structured (DynamoDB), unstructured (OpenSearch), memory, or summaries.
# All retrievers implement a shared BaseRetriever interface.