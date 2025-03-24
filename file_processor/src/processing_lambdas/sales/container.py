import os

from dependency_injector import providers
from file_processor.adapters.aoss_adapter import AOSSAdapter

from file_processor.om_core.core_container import CoreContainer
from file_processor.repository.aoss.aoss_repository import AOSSRepository
from file_processor.services.processing_service.sales.sales_processor_service import SalesProcessorService
from file_processor.repository.dynamodb.dynamo_repository import DynamoRepository
from file_processor.adapters.s3_adapter import S3Adapter

class SalesWorkerContainer(CoreContainer):
    """Sales Worker Lambda-specific container, extending core utilities."""
    sales_config = providers.Configuration()
    # Load configuration
    sales_config.from_yaml(os.path.join(os.path.dirname(__file__), '..', '..', 'config', 'infra_config', 'lambda_config.yaml'))
    print("Loaded Config:", sales_config())
    # ✅ Sales-Specific Dependencies
    s3_adapter = providers.Singleton(
        S3Adapter,
        config=sales_config,
        logger=CoreContainer.logger
    )

    dynamo_repository = providers.Singleton(
        DynamoRepository,
        dynamodb_client=CoreContainer.aws_clients.provided.dynamodb_client,  # 🔹 Now using AWSClientProvider
        config=sales_config,
        logger=CoreContainer.logger
    )

    aoss_adapter = providers.Singleton(
        AOSSRepository,
        aoss_client=CoreContainer.aws_clients.provided.aoss_client,
        config=sales_config,
        logger=CoreContainer.logger
    )

    sales_processor_service = providers.Singleton(
        SalesProcessorService,
        s3_adapter=s3_adapter,
        dynamo_repository=dynamo_repository,
        aoss_adapter = aoss_adapter,
        config=sales_config,
        logger=CoreContainer.logger
    )