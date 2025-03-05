import json
import logging
from dependency_injector.wiring import Provide, inject
from file_processor.dependency_injection.container import Container
from file_processor.services.processing_service.sales_processor_service import SalesProcessorService

# ✅ Initialize Dependency Injection Container (Ensures reuse in AWS Lambda)
container = Container()

def initialize_container():
    """Ensure DI container initializes only once per Lambda cold start."""
    if not hasattr(container, "initialized"):
        container.init_resources()
        container.wire(modules=["file_processor.src.processing_lambdas.sales_lambda"])
        container.initialized = True  # Prevents re-initialization

initialize_container()

# Logging Configuration
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

@inject
def lambda_handler(
        event,
        context,
        sales_service: SalesProcessorService = Provide[Container.sales_processor_service]
):
    """Lambda handler for processing sales data from S3."""
    try:
        logger.info("✅ Sales Processing Lambda Invoked.")

        # Extract S3 event from SQS message body
        sqs_body = json.loads(event["Records"][0]["body"])
        s3_event = sqs_body["Records"][0]  # Extract inner S3 event

        # Process sales file
        result = sales_service.process_sales_data(s3_event)

        return {
            "status": "Processed",
            "message": "Sales data successfully processed.",
            "details": result
        }

    except Exception as e:
        logger.exception("❌ Sales Processing Lambda Failed.")
        return {"status": "Error", "message": str(e)}