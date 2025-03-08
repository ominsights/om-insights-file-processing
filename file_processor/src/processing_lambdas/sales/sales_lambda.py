import json
from dependency_injector.wiring import Provide, inject
from file_processor.src.processing_lambdas.sales.container import Container
from file_processor.services.processing_service.sales.sales_processor_service import SalesProcessorService
from file_processor.utils.logger import Logger

# ✅ Use centralized logger
logger = Logger()
# Add this at the end of the file
container = Container()

@logger.inject_lambda_context(correlation_id_path=Logger.OM_CORRELATION_ID_PATH)
@inject
def lambda_handler(
    event,
    context,
    sales_service: SalesProcessorService = Provide[Container.sales_processor_service]
):
    """Lambda handler for processing sales data from S3."""
    try:
        logger.info("✅ Sales Processing Lambda Invoked.")

        # Extract metadata directly from the SQS message body
        sqs_body = json.loads(event["Records"][0]["body"])

        # Directly pass metadata to your service
        result = sales_service.process_sales_data(sqs_body)

        logger.info(f"✅ Processing result: {result}")

        return {
            "status": "Processed",
            "message": "Sales data successfully processed.",
            "details": result
        }

    except Exception as e:
        logger.exception("❌ Sales Processing Lambda Failed.")
        return {"status": "Error", "message": str(e)}

# Wire the container to allow dependency injection in the lambda_handler
container.wire(modules=[__name__])