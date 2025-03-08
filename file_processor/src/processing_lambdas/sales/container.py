from dependency_injector import containers, providers
from file_processor.adapters.s3_adapter import S3Adapter
from file_processor.repository.dynamodb.dynamo_repository import DynamoRepository
from file_processor.services.processing_service.sales.sales_processor_service import SalesProcessorService
from file_processor.utils.logger import Logger

class Container(containers.DeclarativeContainer):
    """Dependency Injection Container for managing application dependencies."""

    config = providers.Configuration()

    wiring_config = containers.WiringConfiguration(modules=[
        "file_processor.src.processing_lambdas.sales.sales_lambda",
    ])

    # Logger
    logger = providers.Singleton(Logger)

    # S3 Adapter
    s3_adapter = providers.Singleton(
        S3Adapter,
        config=config.s3,
        logger=logger
    )

    # DynamoDB Repository
    dynamo_repository = providers.Singleton(
        DynamoRepository,
        config=config.dynamodb,
        logger=logger
    )

    # Sales Processor Service
    sales_processor_service = providers.Singleton(
        SalesProcessorService,
        s3_adapter=s3_adapter,
        dynamo_repository=dynamo_repository,
        logger=logger
    )