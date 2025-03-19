import html
import re
from typing import List

import inflect
from bs4 import BeautifulSoup
from textblob import TextBlob
from word2number import w2n  # Converts words to numbers


class TextPreprocessor:
    """Utility for preprocessing text before chunking, including bidirectional number conversion."""

    @staticmethod
    def preprocess(text: str, convert_numbers: bool = False, convert_words: bool = True) -> str:
        """
        Apply multiple text preprocessing steps.

        Args:
            text (str): Raw input text
            convert_numbers (bool): If True, converts numbers to words
            convert_words (bool): If True, converts number words back to digits

        Returns:
            str: Cleaned and preprocessed text
        """
        # 1. Decode HTML entities
        text = html.unescape(text)

        # 2. Remove HTML tags
        text = BeautifulSoup(text, "lxml").get_text()

        # 3. Remove special characters (keeps alphanumeric and spaces)
        text = re.sub(r"[^a-zA-Z0-9\s]", "", text)

        # 4. Convert to lowercase
        text = text.lower()

        # 5. Remove extra whitespaces
        text = re.sub(r'\s+', ' ', text).strip()

        # 6. Standardize encoding (UTF-8)
        text = text.encode("utf-8").decode("utf-8")

        # 7. Spell Check (Optional for large texts)
        text = str(TextBlob(text).correct())

        # 8. Convert numbers to words (if enabled)
        if convert_numbers:
            text = TextPreprocessor.convert_numbers_to_words(text)

        # 9. Convert words back to numbers (if enabled)
        if convert_words:
            text = TextPreprocessor.convert_words_to_numbers(text)

        return text

    @staticmethod
    def convert_numbers_to_words(text: str) -> str:
        """
        Convert numeric values (e.g., '100') into words (e.g., 'one hundred').
        """
        p = inflect.engine()
        return re.sub(r'\b\d+\b', lambda x: p.number_to_words(x.group()), text)

    @staticmethod
    def convert_words_to_numbers(text: str) -> str:
        """
        Convert words that represent numbers (e.g., 'one hundred') into digits ('100').

        Args:
            text (str): Text containing number words to convert

        Returns:
            str: Text with number words converted to digits
        """
        words: List[str] = text.split()
        result: List[str] = []

        for word in words:
            try:
                # Convert if possible
                result.append(str(w2n.word_to_num(word)))
            except ValueError:
                # Keep original word if not a valid number word
                result.append(word)

        return " ".join(result)