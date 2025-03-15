import os

import boto3
from dependency_injector import containers, providers
from file_processor.adapters.s3_adapter import S3Adapter
from file_processor.repository.dynamodb.dynamo_repository import DynamoRepository
from file_processor.services.processing_service.sales.sales_processor_service import SalesProcessorService
from file_processor.om_core.utils.logging.logger import Logger

class Container(containers.DeclarativeContainer):
    """Dependency Injection Container for managing application dependencies."""
    config = providers.Configuration()

    # Load configuration
    config.from_yaml(os.path.join(os.path.dirname(__file__), '..', '..', 'config', 'lambda_config.yaml'))

    # Logger
    logger = providers.Singleton(Logger)

    # ✅ AWS Clients (DynamoDB)
    dynamodb_client = providers.Singleton(boto3.client, "dynamodb")
    # S3 Adapter
    s3_adapter = providers.Singleton(
        S3Adapter,
        config=config,
        logger=logger
    )

    # DynamoDB Repository
    dynamo_repository = providers.Singleton(
        DynamoRepository,
        dynamodb_client=dynamodb_client,  # Injecting real DynamoDB client
        config=config,
        logger=logger
    )

    # Sales Processor Service
    sales_processor_service = providers.Singleton(
        SalesProcessorService,
        s3_adapter=s3_adapter,
        dynamo_repository=dynamo_repository,
        logger=logger
    )
    # Add wiring configuration
    wiring_config = containers.WiringConfiguration(modules=[
        "file_processor.src.processing_lambdas.sales.sales_lambda",
    ])