import os
import spacy
import boto3
import tarfile
from typing import List, Dict, Any


class SpacyProcessor:
    """Handles Spacy model loading, ensuring best performance with EFS."""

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

    @staticmethod
    def ensure_model_downloaded(model_path: str, model_name: str, s3_key: str):
        """Ensures that a Spacy model exists in EFS. If missing, downloads from S3."""
        if os.path.exists(model_path):
            print(f"✅ Spacy model already exists in EFS: {model_path}")
            return True

        print(f"⚠️ Spacy model missing in EFS: {model_path}. Fetching from S3...")
        os.makedirs(model_path, exist_ok=True)

        # ✅ Fetch from S3 & Extract to EFS
        if SpacyProcessor.download_from_s3(s3_key, model_path):
            print(f"✅ Model successfully copied from S3 to EFS: {model_path}")
            return True
        else:
            raise FileNotFoundError(f"❌ Spacy model download failed: {model_name}")

    @staticmethod
    def download_from_s3(s3_key: str, destination: str):
        """Downloads and extracts a Spacy model from S3 to EFS."""
        s3 = boto3.client("s3")
        tar_path = f"{destination}.tar.gz"

        try:
            print(f"⏳ Downloading {s3_key} from S3...")
            s3.download_file(SpacyProcessor.S3_BUCKET_NAME, s3_key, tar_path)

            # ✅ Extract model into EFS
            print(f"⏳ Extracting model to {destination}...")
            with tarfile.open(tar_path, "r:gz") as tar:
                tar.extractall(destination)

            os.remove(tar_path)  # ✅ Clean up extracted archive
            print(f"✅ Model extracted successfully!")
            return True
        except Exception as e:
            print(f"❌ Error downloading model from S3: {str(e)}")
            return False

    @staticmethod
    def get_spacy_model(custom: bool = False):
        """Lazy-loads either the default or a custom Spacy model."""
        model_path = SpacyProcessor.CUSTOM_MODEL_PATH if custom else SpacyProcessor.MODEL_PATH
        model_name = SpacyProcessor.CUSTOM_MODEL_NAME if custom else SpacyProcessor.DEFAULT_MODEL_NAME
        s3_key = SpacyProcessor.S3_CUSTOM_MODEL_KEY if custom else SpacyProcessor.S3_MODEL_KEY

        if model_name in SpacyProcessor.model_cache:
            return SpacyProcessor.model_cache[model_name]  # ✅ Return cached model if available

        # ✅ Load from EFS (If Running Inside Lambda)
        if os.getenv("AWS_LAMBDA_FUNCTION_NAME"):
            if SpacyProcessor.ensure_model_downloaded(model_path, model_name, s3_key):
                print(f"✅ Loading {'Custom' if custom else 'Default'} Spacy model from EFS: {model_path}")
                SpacyProcessor.model_cache[model_name] = spacy.load(model_path, disable=["textcat"])
            else:
                raise FileNotFoundError(f"❌ Spacy model not found in EFS: {model_path}")

        else:
            # ✅ Running Locally - Load Default Model
            print(f"✅ Running locally, loading {'Custom' if custom else 'Default'} Spacy model")
            SpacyProcessor.model_cache[model_name] = spacy.load(model_name, disable=["textcat"])

        return SpacyProcessor.model_cache[model_name]

    @staticmethod
    def process(text_batches: List[str], use_custom_ner: bool = False) -> Dict[str, Any]:
        """
        Processes text batches with Spacy NLP pipeline (NER, POS, Sentence Segmentation).

        Args:
            text_batches: List of text chunks (~1MB each)
            use_custom_ner: Whether to use a custom trained Spacy NER model

        Returns:
            List of structured processed data for each batch.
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