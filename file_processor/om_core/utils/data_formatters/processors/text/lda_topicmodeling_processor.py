# import gensim
# import gensim.corpora as corpora
# from nltk.tokenize import word_tokenize
# from nltk.corpus import stopwords
#
# class LDATopicModel:
#     """Extracts topics from a collection of documents using LDA."""
#
#     def __init__(self, num_topics=3):
#         self.num_topics = num_topics
#
#     def extract_topics(self, documents):
#         """Finds dominant topics in the given documents."""
#         stop_words = set(stopwords.words("english"))
#         processed_docs = [[word.lower() for word in word_tokenize(doc) if word.isalnum() and word.lower() not in stop_words] for doc in documents]
#         dictionary = corpora.Dictionary(processed_docs)
#         corpus = [dictionary.doc2bow(text) for text in processed_docs]
#         lda_model = gensim.models.LdaModel(corpus=corpus, id2word=dictionary, num_topics=self.num_topics)
#         return lda_model.print_topics(num_words=5)