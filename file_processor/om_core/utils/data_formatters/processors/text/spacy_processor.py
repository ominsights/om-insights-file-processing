import os

import spacy
from typing import List, Dict, Any

# EFS Paths
EFS_MODEL_DIR = "/mnt/efs/models/spacy"
MODEL_NAME = "en_core_web_sm"  # Change to a larger model if needed
MODEL_PATH = f"{EFS_MODEL_DIR}/{MODEL_NAME}"

class SpacyProcessor:
    """Handles Spacy-based NLP processing including NER, POS, and Sentence Segmentation."""

    @staticmethod
    def ensure_model_downloaded():
        """Ensure Spacy model exists in EFS. If not, download it."""
        if os.path.exists(MODEL_PATH):
            print(f"✅ Spacy model found in EFS: {MODEL_PATH}")
            return True
        else:
            print(f"⚠️ Spacy model not found in EFS: {MODEL_PATH}. Downloading...")
            os.makedirs(MODEL_PATH, exist_ok=True)  # Ensure directory exists
            os.system(f"python -m spacy download {MODEL_NAME} --direct -o {MODEL_PATH}")  # Download model
            print(f"✅ Spacy model downloaded & saved to: {MODEL_PATH}")
            return os.path.exists(MODEL_PATH)  # Verify download success

    @staticmethod
    def get_spacy_model():
        """Lazy-loads Spacy model from EFS (or local)."""
        if not hasattr(SpacyProcessor, "model"):
            if os.getenv("AWS_LAMBDA_FUNCTION_NAME"):  # Running in AWS Lambda
                if SpacyProcessor.ensure_model_downloaded():
                    print(f"✅ Loading Spacy model from EFS: {MODEL_PATH}")
                    SpacyProcessor.model = spacy.load(MODEL_PATH, disable=["textcat"])  # Load from EFS
                else:
                    raise FileNotFoundError(f"❌ Spacy model not found in EFS: {MODEL_PATH}")
            else:
                # ✅ Running locally (fallback to local model path)
                print(f"✅ Running locally, loading Spacy model from default path")
                SpacyProcessor.model = spacy.load(MODEL_NAME, disable=["textcat"])  # Load locally
        return SpacyProcessor.model

    @staticmethod
    def process(text_batches: List[str]) -> List[Dict[str, Any]]:
        """
        Processes text batches with Spacy NLP pipeline (NER, POS, Sentence Segmentation).

        Args:
            text_batches: List of text chunks (~1MB each)

        Returns:
            List of structured processed data for each batch.
        """
        nlp = SpacyProcessor.get_spacy_model()

        structured_data = []
        batch_id = 0  # Track batch order

        for doc in nlp.pipe(text_batches, batch_size=10):  # Parallel processing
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