import os
import tarfile
import threading

import spacy
from file_processor.om_core.utils.data_formatters.processors.text.spacy_processor import SpacyProcessor
from file_processor.om_core.utils.logging.logger import logger
import boto3

# ✅ EFS Paths (Future-ready for multiple models)
EFS_MODEL_DIR = "/mnt/efs/models/spacy"
DEFAULT_MODEL_NAME = "en_core_web_sm"
CUSTOM_MODEL_NAME = "custom_ner_model"  # Placeholder for future trained NER model

# ✅ Model Storage Paths in EFS
MODEL_PATH = f"{EFS_MODEL_DIR}/{DEFAULT_MODEL_NAME}"
CUSTOM_MODEL_PATH = f"{EFS_MODEL_DIR}/{CUSTOM_MODEL_NAME}"

# ✅ S3 Paths for Initial Model Fetch
S3_BUCKET_NAME = "om-insights-model-uploads"
S3_MODEL_KEY = f"spacy-models/{DEFAULT_MODEL_NAME}.tar.gz"
S3_CUSTOM_MODEL_KEY = f"spacy-models/{CUSTOM_MODEL_NAME}.tar.gz"

# ✅ Cache for Loaded Models (Thread-Safe)
model_cache = {}
cache_lock = threading.Lock()

def lambda_handler(event, context):
    def ensure_model_downloaded(model_path: str, model_name: str, s3_key: str):
        """Ensures that a Spacy model exists in EFS. If missing, downloads from S3."""
        if os.path.exists(model_path):
            logger.info(f"✅ Spacy model already exists in EFS: {model_path}")
            return True

        logger.warning(f"⚠️ Spacy model missing in EFS: {model_path}. Fetching from S3...")

        try:
            os.makedirs(model_path, exist_ok=True)
        except PermissionError:
            logger.error(f"❌ Permission denied: Cannot create directory {model_path}")
            return False
        except Exception as e:
            logger.error(f"❌ Error creating directory {model_path}: {str(e)}")
            return False

        # ✅ Fetch from S3 & Extract to EFS
        if download_from_s3(s3_key, model_path):
            logger.info(f"✅ Model successfully copied from S3 to EFS: {model_path}")
            return True
        else:
            raise FileNotFoundError(f"❌ Spacy model download failed: {model_name}")

    def download_from_s3(s3_key: str, destination: str):
        """Downloads and extracts a Spacy model from S3 to EFS with improved error handling."""
        s3 = boto3.client("s3")
        tar_path = f"{destination}.tar.gz"

        try:
            logger.info(f"⏳ Downloading {s3_key} from S3...")
            s3.download_file(S3_BUCKET_NAME, s3_key, tar_path)

            logger.info(f"⏳ Extracting model to {destination}...")
            with tarfile.open(tar_path, "r:gz") as tar:
                tar.extractall(destination)

            logger.info(f"✅ Model extracted successfully!")

        except boto3.exceptions.Boto3Error as s3_error:
            logger.error(f"❌ S3 download error: {s3_error}")
            return False

        except tarfile.TarError as tar_error:
            logger.error(f"❌ TAR extraction error: {tar_error}")
            return False

        finally:
            if os.path.exists(tar_path):
                os.remove(tar_path)
                logger.info(f"🧹 Cleaned up {tar_path}")

        return True

    def get_spacy_model(custom: bool = False):
        """Lazy-loads either the default or a custom Spacy model in a thread-safe manner."""
        model_path = CUSTOM_MODEL_PATH if custom else MODEL_PATH
        model_name = CUSTOM_MODEL_NAME if custom else DEFAULT_MODEL_NAME
        s3_key = S3_CUSTOM_MODEL_KEY if custom else S3_MODEL_KEY

        with cache_lock:  # Ensure thread safety
            if model_name in model_cache:
                return model_cache[model_name]

            if os.getenv("AWS_LAMBDA_FUNCTION_NAME"):
                if SpacyProcessor.ensure_model_downloaded(model_path, model_name, s3_key):
                    logger.info(f"✅ Loading {'Custom' if custom else 'Default'} Spacy model from EFS: {model_path}")
                    model_cache[model_name] = spacy.load(model_path, disable=["textcat"])
                else:
                    raise FileNotFoundError(f"❌ Spacy model not found in EFS: {model_path}")

            else:
                try:
                    logger.info(f"✅ Running locally, loading {'Custom' if custom else 'Default'} Spacy model")
                    model_cache[model_name] = spacy.load(model_name, disable=["textcat"])
                except OSError:
                    logger.error(f"❌ Spacy model '{model_name}' is not installed locally.")
                    raise

            return model_cache[model_name]