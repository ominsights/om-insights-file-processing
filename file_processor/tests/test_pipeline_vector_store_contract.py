import pytest
import json

from file_processor.exceptions import VectorStoreError
from file_processor.models.document import DocumentChunk, DocumentProcessingContext
from file_processor.processing.document_processor import DocumentProcessor


class FakeDocumentsCollection:
	def __init__(self, *, exists=True):
		self.updates = []
		self.exists = exists

	def update_one(self, query, update):
		self.updates.append((query, update))

	def find_one(self, _query, _projection=None):
		if not self.exists:
			return None
		return {"_id": "doc_1"}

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
	def __init__(self, *, fail_on_key_suffix=None, versioned_objects=None):
		self.puts = []
		self.deleted = []
		self.delete_batches = []
		self.fail_on_key_suffix = fail_on_key_suffix
		self.versioned_objects = versioned_objects or []

	def get_object(self, _bucket, _key):
		return b"file bytes"

	def put_object(self, bucket, key, body):
		if self.fail_on_key_suffix and key.endswith(self.fail_on_key_suffix):
			raise RuntimeError(f"failed to write {key}")
		self.puts.append((bucket, key, body))

	def list_objects(self, _bucket, prefix):
		return [{"Key": key} for _bucket, key, _body in self.puts if key.startswith(prefix)]

	def delete_object(self, bucket, key):
		self.deleted.append((bucket, key))
		self.puts = [item for item in self.puts if item[1] != key]

	def list_object_versions(self, _bucket, prefix):
		return [obj for obj in self.versioned_objects if obj["Key"].startswith(prefix)]

	def delete_objects(self, bucket, objects):
		self.delete_batches.append((bucket, objects))
		keys = {obj["Key"] for obj in objects}
		self.puts = [item for item in self.puts if item[1] not in keys]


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
		self.delete_calls = []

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

	def delete_vectors(self, document_id, index_name):
		self.delete_calls.append((document_id, index_name))
		return 1


class PartialWriteFailureStore(FakeVectorStore):
	def store_vectors(self, vectors, index_name):
		self.calls += 1
		self.vectors = vectors[:1]
		self.index_name = index_name
		raise VectorStoreError(
			message="partial write failed",
			store_type="fake",
			operation="store_vectors",
		)


class PublishingVectorStore(FakeVectorStore):
	def __init__(self, *, publish_should_fail=False, publish_count=1):
		super().__init__()
		self.publish_should_fail = publish_should_fail
		self.publish_count = publish_count
		self.publish_calls = []

	def publish_vectors(self, document_id, business_id, index_name):
		self.publish_calls.append((document_id, business_id, index_name))
		if self.publish_should_fail:
			raise VectorStoreError(
				message="vector publish failed",
				store_type="fake",
				operation="publish_vectors",
			)
		return self.publish_count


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


def make_processor(chunk_indexes, *, chunker=None, embedder=None, document_exists=True, storage=None):
	documents = FakeDocumentsCollection(exists=document_exists)
	storage = storage or FakeStorageAdapter()
	processor = DocumentProcessor(
		parser=FakeParser(),
		chunker=chunker or FakeChunker(),
		embedder=embedder or FakeEmbedder(),
		object_storage=storage,
		mongo_client=FakeMongoClient(documents),
		chunk_indexes=chunk_indexes,
		config={
			"mongodb": {"database": "test"},
			"s3": {"documents_bucket": "processed"},
			"embedding": {
				"provider": "openai",
				"model": "text-embedding-3-small",
				"dimensions": 1536,
			},
			"context_metadata": {
				"allowed_keys": [
					"document_type",
					"matter_id",
					"project_id",
					"source_order_id",
				],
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


def test_primary_chunk_index_partial_failure_triggers_rollback():
	primary = PartialWriteFailureStore()
	processor, documents, storage = make_processor([primary])

	result = processor.process(make_context())

	assert result.status == "failed"
	assert documents.last_set["status"] == "failed"
	assert "partial write failed" in documents.last_set["processing_error"]
	assert primary.calls == 1
	assert primary.delete_calls == [("doc_1", "default/biz_1/documents")]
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
		"processed/biz_1/doc_1/chunks.jsonl",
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


def test_vector_store_publish_runs_before_completed_status():
	primary = PublishingVectorStore()
	processor, documents, _storage = make_processor([primary])

	result = processor.process(make_context())

	assert result.status == "completed"
	assert primary.publish_calls == [("doc_1", "biz_1", "default/biz_1/documents")]
	assert documents.last_set["status"] == "completed"


def test_primary_vector_publish_failure_marks_document_failed_and_rolls_back():
	primary = PublishingVectorStore(publish_should_fail=True)
	processor, documents, storage = make_processor([primary])

	result = processor.process(make_context())

	assert result.status == "failed"
	assert documents.last_set["status"] == "failed"
	assert primary.publish_calls == [("doc_1", "biz_1", "default/biz_1/documents")]
	assert primary.delete_calls == [("doc_1", "default/biz_1/documents")]
	assert storage.deleted == [
		("processed", "processed/biz_1/doc_1/extracted.md"),
		("processed", "processed/biz_1/doc_1/metadata.json"),
		("processed", "processed/biz_1/doc_1/chunks.jsonl"),
	]


def test_primary_vector_publish_count_mismatch_marks_document_failed_and_rolls_back():
	primary = PublishingVectorStore(publish_count=0)
	processor, documents, storage = make_processor([primary])

	result = processor.process(make_context())

	assert result.status == "failed"
	assert documents.last_set["status"] == "failed"
	assert "publish count mismatch" in documents.last_set["processing_error"]
	assert primary.publish_calls == [("doc_1", "biz_1", "default/biz_1/documents")]
	assert primary.delete_calls == [("doc_1", "default/biz_1/documents")]
	assert storage.deleted == [
		("processed", "processed/biz_1/doc_1/extracted.md"),
		("processed", "processed/biz_1/doc_1/metadata.json"),
		("processed", "processed/biz_1/doc_1/chunks.jsonl"),
	]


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
	assert len(storage.puts) == 3


def test_knowledge_base_mode_skips_chunk_embed_and_chunk_indexes():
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


def test_deleted_document_before_store_never_writes_vectors_or_reference_files():
	primary = FakeVectorStore()
	processor, documents, storage = make_processor([primary], document_exists=False)

	result = processor.process(make_context())

	assert result.status == "failed"
	assert result.error_message == "document_deleted_during_processing"
	assert documents.last_set["status"] == "failed"
	assert documents.last_set["processing_error"] == "document_deleted_during_processing"
	assert primary.calls == 0
	assert primary.delete_calls == []
	assert storage.puts == []


def test_deleted_document_after_store_rolls_back_vectors_and_skips_reference_files():
	primary = FakeVectorStore()
	processor, documents, storage = make_processor([primary])
	original_find_one = documents.find_one
	remaining_checks = {"count": 1}

	def find_one_then_deleted(query, projection=None):
		if remaining_checks["count"] > 0:
			remaining_checks["count"] -= 1
			return original_find_one(query, projection)
		return None

	documents.find_one = find_one_then_deleted

	result = processor.process(make_context())

	assert result.status == "failed"
	assert result.error_message == "document_deleted_during_processing"
	assert primary.calls == 1
	assert primary.delete_calls == [("doc_1", "default/biz_1/documents")]
	assert storage.puts == []


def test_deleted_document_after_reference_write_rolls_back_vectors_and_reference_files():
	primary = FakeVectorStore()
	processor, documents, storage = make_processor([primary])
	original_find_one = documents.find_one
	remaining_checks = {"count": 3}

	def find_one_then_deleted(query, projection=None):
		if remaining_checks["count"] > 0:
			remaining_checks["count"] -= 1
			return original_find_one(query, projection)
		return None

	documents.find_one = find_one_then_deleted

	result = processor.process(make_context())

	assert result.status == "failed"
	assert result.error_message == "document_deleted_during_processing"
	assert primary.calls == 1
	assert primary.delete_calls == [("doc_1", "default/biz_1/documents")]
	assert storage.puts == []
	assert [key for _bucket, key in storage.deleted] == [
		"processed/biz_1/doc_1/extracted.md",
		"processed/biz_1/doc_1/metadata.json",
		"processed/biz_1/doc_1/chunks.jsonl",
	]


def test_deleted_document_after_publish_rolls_back_published_chunks_and_reference_files():
	primary = PublishingVectorStore()
	processor, documents, storage = make_processor([primary])
	original_find_one = documents.find_one
	remaining_checks = {"count": 4}

	def find_one_then_deleted(query, projection=None):
		if remaining_checks["count"] > 0:
			remaining_checks["count"] -= 1
			return original_find_one(query, projection)
		return None

	documents.find_one = find_one_then_deleted

	result = processor.process(make_context())

	assert result.status == "failed"
	assert result.error_message == "document_deleted_during_processing"
	assert primary.publish_calls == [("doc_1", "biz_1", "default/biz_1/documents")]
	assert primary.delete_calls == [("doc_1", "default/biz_1/documents")]
	assert [key for _bucket, key in storage.deleted] == [
		"processed/biz_1/doc_1/extracted.md",
		"processed/biz_1/doc_1/metadata.json",
		"processed/biz_1/doc_1/chunks.jsonl",
	]


def test_reference_write_failure_rolls_back_vectors_and_partial_reference_files():
	primary = FakeVectorStore()
	storage = FakeStorageAdapter(fail_on_key_suffix="metadata.json")
	processor, documents, storage = make_processor([primary], storage=storage)

	result = processor.process(make_context())

	assert result.status == "failed"
	assert "failed to write" in documents.last_set["processing_error"]
	assert primary.calls == 1
	assert primary.delete_calls == [("doc_1", "default/biz_1/documents")]
	assert storage.puts == []
	assert [key for _bucket, key in storage.deleted] == [
		"processed/biz_1/doc_1/extracted.md",
	]


def test_reference_rollback_purges_s3_object_versions_when_available():
	primary = FakeVectorStore()
	storage = FakeStorageAdapter(
		versioned_objects=[
			{"Key": "processed/biz_1/doc_1/extracted.md", "VersionId": "v1"},
			{"Key": "processed/biz_1/doc_1/metadata.json", "VersionId": "v2"},
			{"Key": "processed/biz_1/doc_1/chunks.jsonl", "VersionId": "v3"},
		]
	)
	processor, documents, storage = make_processor([primary], storage=storage)
	original_find_one = documents.find_one
	remaining_checks = {"count": 3}

	def find_one_then_deleted(query, projection=None):
		if remaining_checks["count"] > 0:
			remaining_checks["count"] -= 1
			return original_find_one(query, projection)
		return None

	documents.find_one = find_one_then_deleted

	result = processor.process(make_context())

	assert result.status == "failed"
	assert primary.delete_calls == [("doc_1", "default/biz_1/documents")]
	assert storage.deleted == []
	assert storage.delete_batches == [
		("processed", [
			{"Key": "processed/biz_1/doc_1/extracted.md", "VersionId": "v1"},
			{"Key": "processed/biz_1/doc_1/metadata.json", "VersionId": "v2"},
			{"Key": "processed/biz_1/doc_1/chunks.jsonl", "VersionId": "v3"},
		])
	]


def test_chunks_jsonl_is_written_with_restore_payload():
	primary = FakeVectorStore()
	processor, _documents, storage = make_processor([primary])

	result = processor.process(make_context())

	assert result.status == "completed"
	chunks_put = next(body for _bucket, key, body in storage.puts if key.endswith("chunks.jsonl"))
	lines = chunks_put.decode("utf-8").strip().splitlines()
	assert len(lines) == 1
	record = json.loads(lines[0])
	assert record["chunk_index"] == 0
	assert record["content"] == "Useful document text."
	assert record["heading"] == "Heading"
	assert record["embedding_provider"] == "openai"
	assert record["embedding_model"] == "text-embedding-3-small"
	assert record["embedding_dimensions"] == 3
	assert record["embedding"] == [0.1, 0.2, 0.3]
