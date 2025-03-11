import json
from dependency_injector.wiring import Provide, inject
from file_processor.src.processing_lambdas.sales.container import Container
from file_processor.services.processing_service.sales.sales_processor_service import SalesProcessorService
from file_processor.utils.logging.logger import Logger

# ✅ Initialize the Dependency Injection Container
container = Container()

# ✅ Use centralized logger
logger = container.logger()

# Lazy-loaded resources (Heavy model initialization)
_model = None  # Global variable for lazy loading

def load_embedding_model():
    global _model
    if _model is None:
        logger.info("🚀 Lazily loading embedding model...")
        from sentence_transformers import SentenceTransformer
        _model = SentenceTransformer('all-MiniLM-L6-v2')
    return _model

@logger.inject_lambda_context(correlation_id_path=Logger.OM_CORRELATION_ID_PATH)
@inject
def lambda_handler(
        event,
        context,
        sales_service: SalesProcessorService = Provide[Container.sales_processor_service],
):
    """Lambda handler for processing sales data from SQS event."""
    try:
        logger.info("✅ Sales Processing Lambda Invoked.")

        # ✅ Check if SQS event contains `Records`
        if "Records" not in event or not event["Records"]:
            raise ValueError("Invalid SQS Event: No Records found.")

        # ✅ Extract metadata directly from the SQS message body
        try:
            sqs_body = json.loads(event["Records"][0]["body"])  # Load JSON from body
        except json.JSONDecodeError as e:
            raise ValueError(f"Invalid SQS message format: {e}")

        logger.info(f"📩 Received SQS Message: {json.dumps(sqs_body, indent=2)}")

        # Trigger lazy loading explicitly before processing data
        load_embedding_model()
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


# ✅ Wire the container to allow dependency injection in the lambda_handler
container.wire(modules=[__name__])