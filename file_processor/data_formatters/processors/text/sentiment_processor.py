from textblob import TextBlob
from typing import Dict

class SentimentProcessor:
    """Handles Sentiment Analysis (Uses TextBlob for now, supports custom models later)."""

    @staticmethod
    def analyze_sentiment(text: str) -> Dict[str, str]:
        """
        Analyzes sentiment using TextBlob (replaceable with a custom trained model later).

        Args:
            text: Input text

        Returns:
            Dictionary containing sentiment polarity & classification.
        """
        analysis = TextBlob(text)
        polarity = analysis.sentiment.polarity  # Sentiment score (-1 to 1)

        # Classify sentiment based on polarity
        if polarity > 0.2:
            sentiment = "Positive"
        elif polarity < -0.2:
            sentiment = "Negative"
        else:
            sentiment = "Neutral"

        return {"sentiment": sentiment, "polarity": polarity}

    @staticmethod
    def analyze_batch(text_batches: list) -> list:
        """
        Runs sentiment analysis on multiple text batches.

        Args:
            text_batches: List of text chunks (~1MB each)

        Returns:
            List of sentiment scores for each batch.
        """
        return [SentimentProcessor.analyze_sentiment(text) for text in text_batches]