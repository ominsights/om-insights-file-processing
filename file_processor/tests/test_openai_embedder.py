import sys
import types

from file_processor.adapters.embeddings.openai import OpenAIEmbedder


class _EmbeddingItem:
	def __init__(self, value):
		self.embedding = [float(value)]


class _EmbeddingResponse:
	def __init__(self, values):
		self.data = [_EmbeddingItem(value) for value in values]


def test_embed_batch_splits_large_inputs_into_provider_sized_requests(monkeypatch):
	calls = []

	class FakeEmbeddings:
		def create(self, *, model, input):
			calls.append({"model": model, "input": list(input)})
			return _EmbeddingResponse(range(len(calls[-1]["input"])))

	class FakeOpenAIClient:
		def __init__(self, *, api_key, timeout):
			self.embeddings = FakeEmbeddings()

	openai_module = types.ModuleType("openai")
	openai_module.OpenAI = FakeOpenAIClient
	monkeypatch.setitem(sys.modules, "openai", openai_module)

	embedder = OpenAIEmbedder(api_key="test-key", max_batch_size=2)

	embeddings = embedder.embed_batch(["one", "two", "three", "four", "five"])

	assert [call["input"] for call in calls] == [["one", "two"], ["three", "four"], ["five"]]
	assert len(embeddings) == 5


def test_embed_batch_coerces_invalid_batch_size_to_safe_minimum(monkeypatch):
	class FakeEmbeddings:
		def create(self, *, model, input):
			return _EmbeddingResponse(range(len(input)))

	class FakeOpenAIClient:
		def __init__(self, *, api_key, timeout):
			self.embeddings = FakeEmbeddings()

	openai_module = types.ModuleType("openai")
	openai_module.OpenAI = FakeOpenAIClient
	monkeypatch.setitem(sys.modules, "openai", openai_module)

	embedder = OpenAIEmbedder(api_key="test-key", max_batch_size=0)

	assert embedder.max_batch_size == 128
