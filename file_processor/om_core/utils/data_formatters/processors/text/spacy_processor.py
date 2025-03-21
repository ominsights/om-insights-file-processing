import os
import threading
import tarfile
import boto3
import spacy
from typing import List, Dict, Any, Optional
from botocore.exceptions import ClientError
from file_processor.om_core.utils.logging.logger import Logger
logger = Logger()
# ✅ Constants
S3_BUCKET_NAME = "om-insights-model-uploads"
S3_KEY = "spacy_model/en_core_web_sm.tar.gz"
EFS_MODEL_DIR = "/mnt/efs/models/spacy/en_core_web_sm"
TMP_TAR_PATH = "/tmp/en_core_web_sm.tar.gz"

# ✅ Thread-safe model cache
model_cache = {}
cache_lock = threading.Lock()

s3 = boto3.client("s3")

class SpacyProcessor:
    @staticmethod
    def ensure_model_downloaded():
        """
        Ensures the spaCy model is in EFS. If missing, downloads from S3 and extracts it.
        """
        if os.path.exists(EFS_MODEL_DIR) and os.path.exists(os.path.join(EFS_MODEL_DIR, "config.cfg")):
            logger.info(f"✅ Model already exists in EFS: {EFS_MODEL_DIR}")
            return True

        logger.warning(f"⚠️ Model missing in EFS: {EFS_MODEL_DIR}. Downloading from S3...")

        try:
            os.makedirs(EFS_MODEL_DIR, exist_ok=True)
        except Exception as e:
            logger.error(f"❌ Error creating EFS directory: {e}")
            return False

        # ✅ Download from S3
        if SpacyProcessor.download_from_s3():
            logger.info(f"✅ Model successfully extracted to EFS: {EFS_MODEL_DIR}")
            return True
        else:
            raise FileNotFoundError(f"❌ Model download failed from S3.")

    @staticmethod
    def download_from_s3():
        """
        Downloads and extracts the SpaCy model from S3 to EFS.
        """
        try:
            logger.info(f"⬇️ Downloading model from s3://{S3_BUCKET_NAME}/{S3_KEY}")
            s3.download_file(S3_BUCKET_NAME, S3_KEY, TMP_TAR_PATH)
            logger.info("✅ Download complete")

            logger.info("📦 Extracting model to EFS...")
            with tarfile.open(TMP_TAR_PATH, "r:gz") as tar:
                tar.extractall(path="/mnt/efs/models/spacy")

            logger.info(f"✅ Model extracted successfully to: {EFS_MODEL_DIR}")

        except ClientError as e:
            logger.error(f"❌ S3 download error: {e}")
            return False
        except tarfile.TarError as e:
            logger.error(f"❌ TAR extraction error: {e}")
            return False
        except Exception as e:
            logger.error(f"❌ Unexpected error during model download: {e}")
            return False
        finally:
            if os.path.exists(TMP_TAR_PATH):
                os.remove(TMP_TAR_PATH)
                logger.info("🧹 Cleaned up temporary tar.gz file")

        return True

    @staticmethod
    def get_spacy_model(
            disable_components: Optional[List[str]] = None,
            use_sentencizer: bool = False
    ):
        """
        Loads the SpaCy model (from EFS in AWS Lambda or locally).

        Args:
            disable_components: List of pipeline components to disable for performance (e.g. ["parser"]).
                               If None, uses the default pipeline in the model.
            use_sentencizer: If True, adds a lightweight 'sentencizer' instead of the full parser
                             to handle sentence splitting.
                             This can speed up large-scale processing if you only need basic
                             sentence boundaries.

        Returns:
            A loaded spaCy Language object.
        """
        # Use a cache key that depends on disabled components + sentencizer usage
        cache_key = f"spacy_model_{str(disable_components)}_{use_sentencizer}"

        with cache_lock:
            if cache_key in model_cache:
                return model_cache[cache_key]

            # ✅ Check if running in AWS Lambda
            if os.getenv("AWS_LAMBDA_FUNCTION_NAME"):
                logger.info("🟢 Running in AWS Lambda - Using EFS for model storage.")
                SpacyProcessor.ensure_model_downloaded()
                model_path = EFS_MODEL_DIR
            else:
                logger.info("🖥️ Running locally - Using installed SpaCy model.")
                model_path = "en_core_web_sm"  # Use local installation

            logger.info(f"📦 Loading spaCy model from: {model_path}")
            # Load model without some pipeline components if desired
            nlp = spacy.load(model_path, disable=disable_components or [])

            # If user wants the 'sentencizer' instead of the parser for sentence splitting
            if use_sentencizer:
                # Remove parser if it exists, to avoid conflict
                if "parser" in nlp.pipe_names:
                    nlp.remove_pipe("parser")
                # Add sentencizer if not present
                if "sentencizer" not in nlp.pipe_names:
                    sentencizer = nlp.create_pipe("sentencizer")
                    nlp.add_pipe(sentencizer, first=True)  # Add at the front

            # Cache the pipeline
            model_cache[cache_key] = nlp

            return nlp

    @staticmethod
    def process(
            text_batches: List[str],
            batch_size: int = 10,
            n_process: int = 1,
            disable_components: Optional[List[str]] = None,
            use_sentencizer: bool = False
    ) -> Dict[str, Any]:
        """
        Processes text batches with SpaCy (NER, POS, Sentence Segmentation).
        Leverages spaCy's nlp.pipe for efficient, possibly parallel processing.

        Args:
            text_batches: List of text chunks (~1MB each or any size).
            batch_size: The size of the mini-batches spaCy processes at once.
            n_process: Number of processors (cores) to use. For parallel processing:
                       - set n_process = -1 for "all available cores".
                       - set n_process = 1 (default) for single-threaded.
            disable_components: List of pipeline components to disable (speeds up processing).
            use_sentencizer: If True, uses a simple sentencizer for sentence splitting(custome one) Parser is default one
                             (disables the parser).

        Returns:
            A dictionary containing:
              - structured_batches: List of processed data (sentences, entities, pos) per batch
              - merged_named_entities: Deduplicated merged NER from all batches
        """
        # Load the model with optional components disabled or replaced
        nlp = SpacyProcessor.get_spacy_model(
            disable_components=disable_components,
            use_sentencizer=use_sentencizer
        )

        structured_data = []
        batch_id = 0

        # spaCy's nlp.pipe is more efficient for large dataƒ,
        # especially if you set n_process > 1 (and have enough CPU cores).
        # For AWS Lambda, you might keep n_process=1 due to limited concurrency.
        for doc in nlp.pipe(text_batches, batch_size=batch_size, n_process=n_process):
            batch_id += 1
            structured_data.append({
                "batch_id": batch_id,
                "sentences": SpacyProcessor.extract_sentences(doc),
                "named_entities": SpacyProcessor.extract_named_entities(doc),
                "pos_tags": SpacyProcessor.extract_pos_tags(doc),
            })

        # Optionally merge named entities across batches to fix split entity issues
        merged_named_entities = SpacyProcessor.merge_named_entities(structured_data)

        return {
            "structured_batches": structured_data,
            "merged_named_entities": merged_named_entities
        }

    @staticmethod
    def extract_sentences(doc) -> List[str]:
        """
        Extracts sentences from the document with proper segmentation
        (parser-based or sentencizer-based, depending on pipeline).
        """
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
        # We skip punctuation for clarity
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


# ✅ Preload models in AWS Lambda environment to reduce cold start time (optional)
if os.getenv("AWS_LAMBDA_FUNCTION_NAME"):
    try:
        # Example: preload with the default pipeline (parser-based)
        SpacyProcessor.get_spacy_model()
        logger.info("✅ Preloaded spaCy model in Lambda environment.")
    except Exception as e:
        logger.error(f"❌ Failed to preload spaCy model: {e}")