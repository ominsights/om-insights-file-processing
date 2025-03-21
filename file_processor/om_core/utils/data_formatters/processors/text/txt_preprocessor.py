import html
import re
import unicodedata
from typing import List
from bs4 import BeautifulSoup
from word2number import w2n

# Additional synonyms/keywords for currency (Indian + international)
CURRENCY_KEYWORDS = {
    "dollar", "dollars", "usd", "rupee", "rupees", "rs", "rs.", "inr", "inr.", "₹", "$", "bucks"
}

# Common Indian multipliers, plus others
MULTIPLIERS = {
    "hundred", "thousand", "million", "billion",
    "lakh", "lakhs", "lac", "lacs", "crore", "crores"
}

# Regex patterns to detect phone, email, and URLs
PHONE_REGEX = re.compile(
    r"(\+?\d{1,3}[-.\s]??\d{2,5}[-.\s]??\d{2,5}[-.\s]??\d{2,9})"
    r"|(\+91\s?\d{10})",
    flags=re.IGNORECASE
)
EMAIL_REGEX = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")
URL_REGEX = re.compile(
    r"(https?://\S+)|(www\.\S+)",
    flags=re.IGNORECASE
)

class TextPreprocessor:
    """
    Optimized Preprocessor for unstructured business text suited for
    Indian SMB contexts and general NLP tasks (SpaCy, Sentiment, TF-IDF).
    """

    @staticmethod
    def preprocess(
        text: str,
        convert_words: bool = False,
        remove_emojis: bool = True,
        replace_with_placeholders: bool = True
    ) -> str:
        """
        Preprocesses raw text to preserve linguistic context for NLP models.

        Args:
            text (str): Raw input text.
            convert_words (bool): Convert number words to digits (e.g., 'ten thousand' → '10000').
            remove_emojis (bool): If True, remove emojis entirely;
                                  else keep them or replace them with <EMOJI> placeholders.
            replace_with_placeholders (bool): If True, phone numbers, emails, and URLs
                                              are replaced with placeholders <PHONE>, <EMAIL>, <URL>.

        Returns:
            str: Cleaned and normalized text.
        """
        # 1. Decode HTML entities
        text = html.unescape(text)

        # 2. Remove HTML tags
        text = BeautifulSoup(text, "lxml").get_text()

        # 3. Normalize Unicode characters (handles multilingual text)
        text = unicodedata.normalize("NFKC", text)

        # 4. Optionally remove or replace emojis
        if remove_emojis:
            # Remove non-ASCII symbols that might be emojis
            text = re.sub(r"[^\w\s.,!?$₹:;'\-\/\"@]", "", text)
        else:
            # Alternatively, replace them with <EMOJI> placeholders
            # (simple approach: anything in the "So" unicode category or beyond typical ASCII)
            text = re.sub(r"[\U00010000-\U0010ffff]+", "<EMOJI>", text)

        # 5. Replace or remove phone numbers, emails, and URLs
        if replace_with_placeholders:
            text = PHONE_REGEX.sub("<PHONE>", text)
            text = EMAIL_REGEX.sub("<EMAIL>", text)
            text = URL_REGEX.sub("<URL>", text)

        # 6. Normalize or unify currency abbreviations
        text = TextPreprocessor._normalize_currencies(text)

        # 7. Remove or unify repeated punctuation (e.g., "!!!" → "!")
        text = re.sub(r"([!?.,])\1+", r"\1", text)

        # 8. Optionally remove unwanted symbols but keep essential punctuation
        # Keep: . , ! ? : ; ' " - / $ ₹
        # Also keep @ if we have <EMAIL> placeholders
        text = re.sub(r"[^a-zA-Z0-9\s.,!?$₹:;'\-\/\"@<>%()+-]", "", text)
        # 9. Remove extra whitespace
        text = re.sub(r"\s+", " ", text).strip()

        # 10. Encode to UTF-8 and decode back (normalize encoding)
        text = text.encode("utf-8").decode("utf-8")

        # 11. Convert number words to digits
        if convert_words:
            text = TextPreprocessor._advanced_word_to_num(text)

        # 12. (Optional) Remove repeated consecutive words
        #     e.g. "hello hello hello" → "hello"
        text = TextPreprocessor._remove_repeated_words(text)

        return text

    @staticmethod
    def _normalize_currencies(text: str) -> str:
        """
        Converts various currency references to a standardized form (optional).
        For instance:
            - 'Rs.', 'rs', 'rupees' → '₹'
            - 'dollars', 'USD' → '$'
        Adjust to your domain if you prefer 'INR' or something else.
        """
        # Simple approach: define small dictionary for expansions
        currency_map = {
            r"\brs\.\b": "₹",
            r"\brs\b": "₹",
            r"\brupees\b": "₹",
            r"\brupee\b": "₹",
            r"\binr\b": "₹",
            r"\binr\.\b": "₹",
            r"\bdollars?\b": "$",
            r"\busd\b": "$",
            r"\bbucks\b": "$"
        }
        # Replace each pattern with standard symbol
        for pattern, repl in currency_map.items():
            text = re.sub(pattern, repl, text, flags=re.IGNORECASE)
        return text

    @staticmethod
    def _remove_repeated_words(text: str) -> str:
        """
        Reduces consecutive duplicate words to a single instance.
        e.g. "hello hello hello, how are you?" -> "hello, how are you?"
        """
        words = text.split()
        if not words:
            return text

        filtered = [words[0]]
        for i in range(1, len(words)):
            if words[i].lower() != words[i - 1].lower():
                filtered.append(words[i])

        return " ".join(filtered)

    @staticmethod
    def _advanced_word_to_num(text: str) -> str:
        """
        Converts multi-word numeric phrases (e.g., "ten thousand rupees")
        into digits (e.g., "10000 rupees"). Attempts to handle Indian numbering
        terms like "lakh", "crore" as well.

        Relies on word2number for basic single-word conversions, but adds
        logic to handle multi-word sequences for Indian contexts.
        """
        words = text.split()
        result_words = []
        skip_until = -1

        i = 0
        while i < len(words):
            if i <= skip_until:
                # If we've already processed a multi-word numeric phrase, just move on
                i += 1
                continue

            w = words[i].lower().strip(",.!?;:'\"")
            # Attempt to parse big multi-word numeric phrases
            # Example: "twenty five thousand" or "two lakh fifty thousand"
            # We'll gather words in a "phrase" until we can't parse them further.
            phrase, length = TextPreprocessor._parse_numeric_phrase(words, i)

            if length > 1:
                # We found a multi-word numeric phrase we can parse
                result_words.append(str(phrase))
                skip_until = i + length - 1
                i += length
            else:
                # Single-word logic: try w2n
                try:
                    converted = w2n.word_to_num(words[i])
                    result_words.append(str(converted))
                except ValueError:
                    # Not a numeric word
                    result_words.append(words[i])
                i += 1

        return " ".join(result_words)

    @staticmethod
    def _parse_numeric_phrase(words: List[str], start_idx: int) -> (int, int):
        """
        Parse a potential multi-word numeric expression starting at 'start_idx'.
        Returns (numeric_value, phrase_length).
        If no multi-word numeric phrase is found, returns (None, 1).

        This is a simplistic approach; you'll want to refine for more complex grammar.
        """
        # We'll accumulate tokens in a buffer until we can't parse them via w2n
        # or we encounter a non-numeric word that's not a recognized multiplier.
        buffer = []
        idx = start_idx

        while idx < len(words):
            w = words[idx].lower().strip(",.!?;:'\"")
            # If w is a recognized numeric or multiplier, add it to buffer
            if TextPreprocessor._is_numeric_word_or_multiplier(w):
                buffer.append(w)
                idx += 1
            else:
                break

        # If the buffer has more than 1 token (e.g., "twenty five thousand"),
        # try to parse them together.
        if len(buffer) > 1:
            phrase_str = " ".join(buffer)
            try:
                numeric_value = w2n.word_to_num(phrase_str)
                # Success. Return numeric_value + length of buffer
                return numeric_value, len(buffer)
            except ValueError:
                # Could not parse multi-word expression
                return None, 1
        else:
            return None, 1

    @staticmethod
    def _is_numeric_word_or_multiplier(word: str) -> bool:
        """
        Returns True if `word` is either:
          - a valid single-word number recognized by w2n (like "twenty", "five")
          - a recognized Indian multiplier (lakh, crore, etc.)
          - a recognized English multiplier (thousand, million, etc.)
        """
        # Quick attempt: if w2n can parse it alone, it's numeric
        try:
            _ = w2n.word_to_num(word)
            return True
        except ValueError:
            pass

        return word in MULTIPLIERS