from sklearn.feature_extraction.text import TfidfVectorizer

class TFIDFProcessor:
    """Extracts keywords using TF-IDF with support for bigrams & trigrams."""

    def __init__(self, max_features=10):
        self.vectorizer = TfidfVectorizer(ngram_range=(1, 3), stop_words="english", max_features=max_features)

    def extract_keywords(self, documents):
        """
        Extracts top TF-IDF keywords and key phrases (N-grams).
        """
        tfidf_matrix = self.vectorizer.fit_transform(documents)
        feature_names = self.vectorizer.get_feature_names_out()
        return {i: feature_names for i in range(len(documents))} # type: ignore