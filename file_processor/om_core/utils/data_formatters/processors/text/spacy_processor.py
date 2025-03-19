import os
import spacy
from typing import List, Dict, Any

# EFS Paths (Future-ready for custom models)
EFS_MODEL_DIR = "/mnt/efs/models/spacy"
DEFAULT_MODEL_NAME = "en_core_web_sm"
CUSTOM_MODEL_NAME = "custom_ner_model"  # Placeholder for future trained NER model
MODEL_PATH = f"{EFS_MODEL_DIR}/{DEFAULT_MODEL_NAME}"
CUSTOM_MODEL_PATH = f"{EFS_MODEL_DIR}/{CUSTOM_MODEL_NAME}"

class SpacyProcessor:
    """Handles Spacy-based NLP processing, supporting default & custom NER models."""

    @staticmethod
    def ensure_model_downloaded(model_path: str, model_name: str):
        """Ensure Spacy model exists in EFS. If not, download it."""
        if os.path.exists(model_path):
            print(f"✅ Spacy model found in EFS: {model_path}")
            return True
        else:
            print(f"⚠️ Spacy model not found in EFS: {model_path}. Downloading...")
            os.makedirs(model_path, exist_ok=True)
            os.system(f"python -m spacy download {model_name} --direct -o {model_path}")
            print(f"✅ Spacy model downloaded & saved to: {model_path}")
            return os.path.exists(model_path)

    @staticmethod
    def get_spacy_model(custom: bool = False):
        """Lazy-loads either the default or a custom Spacy model."""
        model_path = CUSTOM_MODEL_PATH if custom else MODEL_PATH
        model_name = CUSTOM_MODEL_NAME if custom else DEFAULT_MODEL_NAME

        if not hasattr(SpacyProcessor, "model"):
            if os.getenv("AWS_LAMBDA_FUNCTION_NAME"):
                if SpacyProcessor.ensure_model_downloaded(model_path, model_name):
                    print(f"✅ Loading {'Custom' if custom else 'Default'} Spacy model from EFS: {model_path}")
                    SpacyProcessor.model = spacy.load(model_path, disable=["textcat"])
                else:
                    raise FileNotFoundError(f"❌ Spacy model not found in EFS: {model_path}")
            else:
                # Running locally (fallback to local Spacy model)
                print(f"✅ Running locally, loading {'Custom' if custom else 'Default'} Spacy model")
                SpacyProcessor.model = spacy.load(model_name, disable=["textcat"])

        return SpacyProcessor.model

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