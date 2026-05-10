import pytest
import json

from file_processor.exceptions import VectorStoreError
from file_processor.models.document import DocumentChunk, DocumentProcessingContext
from file_processor.processing.pipeline import DocumentProcessor


class FakeDocumentsCollection:
	def __init__(self):
		self.updates = []

	def update_one(self, query, update):
		self.updates.append((query, update))

	@property
	def last_set(self):
		return self.updates[-1][1]["$set"]


class FakeDatabase:
	def __init__(self, documents):
		self._documents = documents

	def __getitem__(self, name):
		if name != "documents":
			raise KeyError(name)
		return self._documents


class FakeMongoClient:
	def __init__(self, documents):
		self._database = FakeDatabase(documents)

	def get_database(self, _name):
		return self._database


class FakeStorageAdapter:
	def __init__(self):
		self.puts = []

	def get_object(self, _bucket, _key):
		return b"file bytes"

	def put_object(self, bucket, key, body):
		self.puts.append((bucket, key, body))


class FakeParser:
	def parse(self, _file_bytes, _filename):
		return "## Heading\nUseful document text."


class FakeChunker:
	def __init__(self):
		self.calls = 0

	def chunk(self, _text):
		self.calls += 1
		return [
			DocumentChunk(
				chunk_index=0,
				content="Useful document text.",
				content_length=21,
				heading="Heading",
				start_char=0,
				end_char=21,
			)
			]


class TwoChunkChunker:
	def chunk(self, _text):
		return [
			DocumentChunk(
				chunk_index=0,
				content="First chunk.",
				content_length=12,
				start_char=0,
				end_char=12,
			),
			DocumentChunk(
				chunk_index=1,
				content="Second chunk.",
				content_length=13,
				start_char=13,
				end_char=26,
			),
		]


class FakeEmbedder:
	model = "text-embedding-3-small"

	def __init__(self):
		self.calls = 0

	def embed_batch(self, texts):
		self.calls += 1
		return [[0.1, 0.2, 0.3] for _ in texts]


class EmptyEmbeddingEmbedder:
	model = "text-embedding-3-small"

	def embed_batch(self, texts):
		return [[] for _ in texts]


class MissingEmbeddingEmbedder:
	model = "text-embedding-3-small"

	def embed_batch(self, _texts):
		return []


class InconsistentDimensionEmbedder:
	model = "text-embedding-3-small"

	def embed_batch(self, _texts):
		return [[0.1, 0.2, 0.3], [0.1]]


class FakeVectorStore:
	def __init__(self, *, should_fail=False):
		self.should_fail = should_fail
		self.calls = 0

	def store_vectors(self, _vectors, _index_name):
		self.calls += 1
		self.vectors = _vectors
		self.index_name = _index_name
		if self.should_fail:
			raise VectorStoreError(
				message="vector write failed",
				store_type="fake",
				operation="store_vectors",
			)


def make_context(*, processing_mode="default", metadata=None):
	return DocumentProcessingContext(
		document_id="doc_1",
		user_id="user_1",
		business_id="biz_1",
		filename="contract.pdf",
		mime_type="application/pdf",
		file_format="pdf",
		s3_bucket="documents",
		s3_key="documents/biz_1/doc_1.pdf",
		file_size=128,
		vertical="all",
		metadata=metadata,
		processing_mode=processing_mode,
	)


def make_processor(vector_stores, *, chunker=None, embedder=None):
	documents = FakeDocumentsCollection()
	storage = FakeStorageAdapter()
	processor = DocumentProcessor(
		parser=FakeParser(),
		chunker=chunker or FakeChunker(),
		bedrock_adapter=embedder or FakeEmbedder(),
		s3_adapter=storage,
		mongo_client=FakeMongoClient(documents),
		vector_stores=vector_stores,
		config={
			"mongodb": {"database": "test"},
			"s3": {"documents_bucket": "processed"},
			"embedding": {
				"provider": "openai",
				"model": "text-embedding-3-small",
				"dimensions": 1536,
			},
		},
	)
	return processor, documents, storage


def test_primary_vector_store_failure_marks_document_failed():
	primary = FakeVectorStore(should_fail=True)
	secondary = FakeVectorStore()
	processor, documents, storage = make_processor([primary, secondary])

	result = processor.process(make_context())

	assert result.status == "failed"
	assert documents.last_set["status"] == "failed"
	assert "processing_error" in documents.last_set
	assert primary.calls == 1
	assert secondary.calls == 0
	assert storage.puts == []


def test_secondary_vector_store_failure_remains_non_fatal():
	primary = FakeVectorStore()
	secondary = FakeVectorStore(should_fail=True)
	processor, documents, storage = make_processor([primary, secondary])

	result = processor.process(make_context())

	assert result.status == "completed"
	assert result.chunks_count == 1
	assert documents.last_set["status"] == "completed"
	assert documents.last_set["chunks_count"] == 1
	assert primary.calls == 1
	assert secondary.calls == 1
	assert [put[1] for put in storage.puts] == [
		"processed/biz_1/doc_1/extracted.md",
		"processed/biz_1/doc_1/metadata.json",
	]


def test_vector_metadata_records_embedding_provider_model_and_actual_dimensions():
	primary = FakeVectorStore()
	processor, _documents, storage = make_processor([primary])

	result = processor.process(make_context())

	assert result.status == "completed"
	vector_metadata = primary.vectors[0]["metadata"]
	assert vector_metadata["embedding_provider"] == "openai"
	assert vector_metadata["embedding_model"] == "text-embedding-3-small"
	assert vector_metadata["embedding_dimensions"] == 3
	metadata_put = next(body for _bucket, key, body in storage.puts if key.endswith("metadata.json"))
	processed_metadata = json.loads(metadata_put.decode("utf-8"))
	assert processed_metadata["embedding_provider"] == "openai"
	assert processed_metadata["embedding_model"] == "text-embedding-3-small"
	assert processed_metadata["embedding_dimensions"] == 3


def test_vector_metadata_preserves_matter_scope_context():
	primary = FakeVectorStore()
	processor, _documents, storage = make_processor([primary])

	result = processor.process(make_context(metadata={
		"document_type": "court_order",
		"matter_id": "matter_1",
		"project_id": "project_1",
		"source_order_id": "order_1",
		"unsafe_nested": {"ignored": True},
	}))

	assert result.status == "completed"
	vector_metadata = primary.vectors[0]["metadata"]
	assert vector_metadata["document_type"] == "court_order"
	assert vector_metadata["matter_id"] == "matter_1"
	assert vector_metadata["project_id"] == "project_1"
	assert vector_metadata["source_order_id"] == "order_1"
	assert "unsafe_nested" not in vector_metadata
	metadata_put = next(body for _bucket, key, body in storage.puts if key.endswith("metadata.json"))
	processed_metadata = json.loads(metadata_put.decode("utf-8"))
	assert processed_metadata["source_metadata"]["matter_id"] == "matter_1"


def test_empty_vector_store_list_completes_with_chunks():
	processor, documents, storage = make_processor([])

	result = processor.process(make_context())

	assert result.status == "completed"
	assert result.chunks_count == 1
	assert documents.last_set["status"] == "completed"
	assert len(storage.puts) == 2


def test_knowledge_base_mode_skips_chunk_embed_and_vector_stores():
	class FailingIfCalledChunker:
		def chunk(self, _text):
			pytest.fail("knowledge_base mode should skip chunking")

	vector_store = FakeVectorStore(should_fail=True)
	processor, documents, storage = make_processor([vector_store], chunker=FailingIfCalledChunker())

	result = processor.process(make_context(processing_mode="knowledge_base"))

	assert result.status == "completed"
	assert result.chunks_count == 0
	assert documents.last_set["status"] == "completed"
	assert documents.last_set["chunks_count"] == 0
	assert vector_store.calls == 0
	assert len(storage.puts) == 2


def test_empty_embedding_vector_marks_document_failed_before_storage():
	primary = FakeVectorStore()
	processor, documents, storage = make_processor([primary], embedder=EmptyEmbeddingEmbedder())

	result = processor.process(make_context())

	assert result.status == "failed"
	assert documents.last_set["status"] == "failed"
	assert "empty vector" in documents.last_set["processing_error"]
	assert primary.calls == 0
	assert storage.puts == []


def test_missing_embedding_vector_marks_document_failed_before_storage():
	primary = FakeVectorStore()
	processor, documents, storage = make_processor([primary], embedder=MissingEmbeddingEmbedder())

	result = processor.process(make_context())

	assert result.status == "failed"
	assert documents.last_set["status"] == "failed"
	assert "different number of vectors" in documents.last_set["processing_error"]
	assert primary.calls == 0
	assert storage.puts == []


def test_inconsistent_embedding_dimensions_mark_document_failed_before_storage():
	primary = FakeVectorStore()
	processor, documents, storage = make_processor(
		[primary],
		chunker=TwoChunkChunker(),
		embedder=InconsistentDimensionEmbedder(),
	)

	result = processor.process(make_context())

	assert result.status == "failed"
	assert documents.last_set["status"] == "failed"
	assert "inconsistent vector dimensions" in documents.last_set["processing_error"]
	assert primary.calls == 0
	assert storage.puts == []
