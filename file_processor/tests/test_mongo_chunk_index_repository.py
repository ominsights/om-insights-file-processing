from file_processor.repositories.mongo_chunk_index import MongoChunkIndexRepository


class _Result:
	def __init__(self, *, deleted_count=0, modified_count=0):
		self.deleted_count = deleted_count
		self.modified_count = modified_count


class FakeChunkCollection:
	def __init__(self):
		self.documents = []
		self.insert_batches = []

	def delete_many(self, query):
		before = len(self.documents)
		self.documents = [doc for doc in self.documents if doc.get("document_id") != query.get("document_id")]
		return _Result(deleted_count=before - len(self.documents))

	def insert_many(self, docs, ordered=True):
		self.insert_batches.append(list(docs))
		self.documents.extend(docs)

	def update_many(self, query, update):
		modified = 0
		for doc in self.documents:
			if doc.get("document_id") == query.get("document_id") and doc.get("target_business_id") == query.get("target_business_id"):
				doc.update(update["$set"])
				for key in update.get("$unset", {}):
					doc.pop(key, None)
				modified += 1
		return _Result(modified_count=modified)

	def find(self, query):
		return [doc for doc in self.documents if all(doc.get(k) == v for k, v in query.items())]


class FakeDatabase:
	def __init__(self):
		self.document_chunks = FakeChunkCollection()

	def __getitem__(self, name):
		if name != "document_chunks":
			raise KeyError(name)
		return self.document_chunks


class FakeMongoClient:
	def __init__(self):
		self.db = FakeDatabase()

	def get_database(self, _name):
		return self.db


def _vector(index: int):
	return {
		"id": f"chunk_doc_1_{index:04d}",
		"vector": [0.1, 0.2, 0.3],
		"metadata": {
			"document_id": "doc_1",
			"user_id": "user_1",
			"business_id": "biz_1",
			"chunk_index": index,
			"content": f"Chunk {index}",
			"embedding_provider": "openai",
			"embedding_model": "text-embedding-3-small",
			"embedding_dimensions": 3,
			"filename": "contract.txt",
			"vertical": "all",
		},
	}


def test_store_vectors_stages_chunks_outside_tenant_scope_until_publish():
	client = FakeMongoClient()
	store = MongoChunkIndexRepository(client, config={"mongodb": {"database": "test", "chunk_insert_batch_size": 2}})

	store.store_vectors([_vector(0), _vector(1), _vector(2)], "default/biz_1/documents")

	chunks = client.db.document_chunks.documents
	assert [len(batch) for batch in client.db.document_chunks.insert_batches] == [2, 1]
	assert all(chunk["business_id"] == "__indexing__:biz_1" for chunk in chunks)
	assert all(chunk["target_business_id"] == "biz_1" for chunk in chunks)
	assert all(chunk["searchable"] is False for chunk in chunks)

	published = store.publish_vectors("doc_1", "biz_1", "default/biz_1/documents")

	assert published == 3
	assert all(chunk["business_id"] == "biz_1" for chunk in chunks)
	assert all(chunk["searchable"] is True for chunk in chunks)
	assert all("target_business_id" not in chunk for chunk in chunks)
