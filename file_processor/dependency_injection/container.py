from dependency_injector import containers, providers
from file_processor.repository.dynamodb.file_repository import Repository
from file_processor.services.service import Service
from file_processor.services.csv_file_processor.file_processor_service import FileProcessorService
import boto3

class Container(containers.DeclarativeContainer):
    """
    Dependency Injection Container for managing application dependencies.
    """
    # ✅ Ensure proper wiring by referencing 'main' correctly.
    wiring_config = containers.WiringConfiguration(modules=[
        "file_processor.src.routing_lambda.main_router_lambda"
    ])
    # Configuration settings (Optional)
    config = providers.Configuration()
    # AWS Clients
    s3_client = providers.Factory(boto3.client, "s3")
    dynamodb_client = providers.Factory(boto3.resource, "dynamodb")

    # ✅ Repository Singleton (Manages DynamoDB table)
    repository = providers.Singleton(
        Repository
    )

    # ✅ Service Singleton
    service = providers.Singleton(
        Service,
        repository=repository
    )

    # ✅ File Processor Service (Includes S3 and Repository for DynamoDB)
    file_processor_service = providers.Singleton(
        FileProcessorService,
        s3_client=s3_client,
        repository=repository
    )
# Scaling and Extending the Container Class:
# 1. Additional Services: As the application grows, add more services to the container to manage additional business logic.
# 2. Configuration Management: Use the container to manage configuration settings, making them easily accessible across the application.
# 3. Environment-Specific Configurations: Implement different container configurations for different environments (e.g., development, production).
# 4. Testing: Use the container to inject mock dependencies during testing, improving testability and isolation.
# 5. Modularization: Keep the container modular by grouping related providers, making it easier to manage and extend.