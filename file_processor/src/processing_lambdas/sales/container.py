import os
from dependency_injector import providers

from utils.core_container import CoreContainer
from file_processor.services.impl.worker_service_impl import WorkerServiceImpl
from file_processor.repository.dynamodb.dynamo_repository import DynamoRepository
from file_processor.adapter.aoss_adapter import AOSSAdapter
from file_processor.adapter.dynamodb_adapter import DynamoDBAdapter
from utils.adapters.s3_adapter import S3Adapter
from utils.logging.logger import Logger

logger = Logger()  # Logger instance for logging

class SalesWorkerContainer(CoreContainer):
    """Sales Worker Lambda-specific container, extending core utilities."""

    # ✅ Load sales-specific config
    sales_config = providers.Configuration()
    sales_config.from_yaml(os.path.join(
        os.path.dirname(__file__),
        '..', '..', '..', 'config',
        'processing_lambdas_config',
        'sales_config.yaml'
    ))
    logger.info("✅ Loaded Sales Config")

    # ✅ S3 Adapter
    s3_adapter = providers.Singleton(
        S3Adapter,
        config=sales_config
    )

    # ✅ AOSS Adapter and Repository
    aoss_adapter = providers.Singleton(
        AOSSAdapter,
        aoss_client=CoreContainer.aws_clients.provided.aoss_client,
        config=sales_config
    )
    aoss_repository = aoss_adapter

    # ✅ DynamoDB Adapter (Repository)
    dynamo_repository = providers.Singleton(
        DynamoDBAdapter,
        dynamodb_client=CoreContainer.aws_clients.provided.dynamodb_client,
        config=sales_config
    )

    # ✅ Register the actual implementation
    worker_service = providers.Singleton(
        WorkerServiceImpl,
        s3_adapter=s3_adapter,
        dynamo_repository=dynamo_repository,
        aoss_repository=aoss_repository,
        config=sales_config
    )
