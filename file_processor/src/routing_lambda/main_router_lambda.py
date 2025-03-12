import os
from dependency_injector.wiring import inject, Provide
from file_processor.src.routing_lambda.container import Container
from file_processor.services.routing_service.routing_service import RoutingService
from file_processor.utils.logging.logger import Logger
from sentence_transformers import SentenceTransformer

# ✅ Define EFS Model Storage Path
EFS_MODEL_DIR = "/mnt/efs/models"
MODEL_NAME = "all-MiniLM-L6-v2"
MODEL_PATH = os.path.join(EFS_MODEL_DIR, MODEL_NAME)


# ✅ Ensure Model is Available in EFS
def ensure_model_downloaded():
    """Ensure the model exists in EFS. If not, download it."""
    if os.path.exists(MODEL_PATH):
        print(f"✅ Model is already in EFS: {MODEL_PATH}")
    else:
        print("⚠️ Model not found in EFS. Downloading...")
        os.makedirs(EFS_MODEL_DIR, exist_ok=True)  # Ensure directory exists
        model = SentenceTransformer(MODEL_NAME)
        model.save(MODEL_PATH)
        print(f"✅ Model downloaded & saved to: {MODEL_PATH}")


# ✅ Run Model Check during Cold Start (Once per Lambda Container)
ensure_model_downloaded()

# ✅ Dependency Injection & Logging
container = Container()

# Use centralized logger
logger = container.logger()

@logger.inject_lambda_context(correlation_id_path=Logger.OM_CORRELATION_ID_PATH)
@inject
def lambda_handler(
    event, 
    context, 
    routing_service: RoutingService = Provide[Container.routing_service]
):
    """Main Lambda function to route processing based on file metadata."""
    return routing_service.route_file(event)

# Wire the container to allow dependency injection in the lambda_handler
container.wire(modules=[__name__])