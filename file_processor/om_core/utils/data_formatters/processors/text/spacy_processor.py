import os
import threading
import logging
import tarfile
import boto3
from boto3.exceptions import Boto3Error
import spacy
from typing import List, Dict, Any

# ✅ Configure logging for production
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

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


class SpacyProcessor:
    @staticmethod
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
        if SpacyProcessor.download_from_s3(s3_key, model_path):
            logger.info(f"✅ Model successfully copied from S3 to EFS: {model_path}")
            return True
        else:
            raise FileNotFoundError(f"❌ Spacy model download failed: {model_name}")

    @staticmethod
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

    @staticmethod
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

    @staticmethod
    def process(text_batches: List[str], use_custom_ner: bool = False) -> Dict[str, Any]:
        """
        Processes text batches with Spacy NLP pipeline (NER, POS, Sentence Segmentation).

        Args:
            text_batches: List of text chunks (~1MB each)
            use_custom_ner: Whether to use a custom trained Spacy NER model

        Returns:
            Dict containing structured processed data for each batch and merged named entities.
        """
        nlp = SpacyProcessor.get_spacy_model(custom=use_custom_ner)

        structured_data = []
        batch_id = 0

        for doc in nlp.pipe(text_batches, batch_size=10):
            batch_id += 1
            structured_data.append({
                "batch_id": batch_id,
                "sentences": SpacyProcessor.extract_sentences(doc),
                "named_entities": SpacyProcessor.extract_named_entities(doc),
                "pos_tags": SpacyProcessor.extract_pos_tags(doc),
            })

        # Merge Named Entities across batches to fix split entity issues
        merged_named_entities = SpacyProcessor.merge_named_entities(structured_data)

        return {
            "structured_batches": structured_data,
            "merged_named_entities": merged_named_entities
        }

    @staticmethod
    def extract_sentences(doc) -> List[str]:
        """Extracts sentences from the document with proper segmentation."""
        return [sent.text.strip() for sent in doc.sents if len(sent.text.strip()) > 1]

    @staticmethod
    def extract_named_entities(doc) -> List[Dict[str, str]]:
        """
        Extracts Named Entities and their types.

        Returns:
            List of {"text": entity_text, "label": entity_type}
        """
        return [{"text": ent.text, "label": ent.label_} for ent in doc.ents]

    @staticmethod
    def extract_pos_tags(doc) -> List[Dict[str, str]]:
        """
        Extracts Part-of-Speech (POS) tags for words.

        Returns:
            List of {"word": token.text, "pos": token.pos_}
        """
        return [{"word": token.text, "pos": token.pos_} for token in doc if not token.is_punct]

    @staticmethod
    def merge_named_entities(structured_data: List[Dict[str, Any]]) -> List[Dict[str, str]]:
        """
        Merges Named Entities across batches to avoid entity splitting.

        Args:
            structured_data: List of processed text batches with extracted named entities.

        Returns:
            List of deduplicated named entities.
        """
        merged_entities = {}
        for batch in structured_data:
            for entity in batch["named_entities"]:
                entity_key = entity["text"].lower()  # Normalize text for merging
                if entity_key not in merged_entities:
                    merged_entities[entity_key] = entity

        return list(merged_entities.values())


# ✅ Preload models in AWS Lambda environment to reduce cold start time
if os.getenv("AWS_LAMBDA_FUNCTION_NAME"):
    try:
        SpacyProcessor.get_spacy_model(custom=False)  # Preload default model
        # SpacyProcessor.get_spacy_model(custom=True)   # Preload custom model in the future
        logger.info("✅ Preloaded Spacy models in Lambda environment.")
    except Exception as e:
        logger.error(f"❌ Failed to preload models: {e}")