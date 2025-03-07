from dependency_injector import containers, providers
import boto3
from file_processor.repository.dynamodb.file_repository import Repository
from file_processor.services.processing_service.sales.sales_processor_service import SalesProcessorService

class Container(containers.DeclarativeContainer):
    """Dependency Injection Container for managing application dependencies."""

    wiring_config = containers.WiringConfiguration(modules=[
        "file_processor.src.processing_lambdas.sales.sales_lambda",
        "file_processor.services.processing_service.sales.sales_processor_service"  # ✅ Add SalesProcessorService
    ])

    # AWS Clients
    s3_client = providers.Factory(boto3.client, "s3")
    dynamodb_client = providers.Factory(boto3.resource, "dynamodb")

    # Repository (Manages DynamoDB table)
    repository = providers.Singleton(Repository)

    # ✅ Ensure Sales Processor Service is a properly instantiated Singleton
    sales_processor_service = providers.Singleton(
        SalesProcessorService,
        s3_client=s3_client,
        repository=repository
    )