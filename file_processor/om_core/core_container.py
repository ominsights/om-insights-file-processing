import os
from dependency_injector import containers, providers

from file_processor.adapters.sqs_adapter import SQSAdapter
from file_processor.om_core.utils.logging.logger import Logger


class CoreContainer(containers.DeclarativeContainer):
    """Core dependency container providing shared utilities and services."""

    # ✅ Common Config (Shared across all Lambdas)
    common_config = providers.Configuration()

    # Load common configurations
    common_config.from_yaml(os.path.join(os.path.dirname(__file__), '..', 'config', 'common_config.yaml'))

    # ✅ Shared Logger
    logger = providers.Singleton(Logger)

    # ✅ SQS Adapter (For async messaging)
    sqs_adapter = providers.Singleton(
        SQSAdapter,
        config=common_config,  # Uses shared config
        logger=logger
    )