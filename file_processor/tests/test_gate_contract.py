from types import SimpleNamespace

from file_processor.ingestion.gate import DocumentGate
from file_processor.models.document import DocumentProcessingMessage


class FakeDocumentsCollection:
	def __init__(self):
		self.updates = []

	def find_one(self, _query, _projection):
		return {"status": "uploaded"}

	def aggregate(self, _pipeline):
		return [{"total_bytes": 0, "count": 1}]

	def count_documents(self, _query):
		return 0

	def update_one(self, query, update):
		self.updates.append((query, update))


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


class FakeS3Client:
	def head_object(self, **_kwargs):
		return {}


class RecordingVerticalLoader:
	def __init__(self):
		self.requested_verticals = []

	def get_limits_for_vertical(self, vertical):
		self.requested_verticals.append(vertical)
		return SimpleNamespace(
			max_file_size_mb=50,
			storage_limit_mb=500,
			document_limit=100,
			max_concurrent_per_user=5,
		)


def make_message(*, vertical=""):
	return DocumentProcessingMessage(
		document_id="doc_1",
		user_id="user_1",
		business_id="biz_1",
		filename="contract.pdf",
		mime_type="application/pdf",
		s3_bucket="documents",
		s3_key="documents/biz_1/doc_1.pdf",
		file_size=128,
		vertical=vertical,
	)


def test_gate_uses_neutral_all_fallback_when_vertical_missing():
	documents = FakeDocumentsCollection()
	vertical_loader = RecordingVerticalLoader()
	gate = DocumentGate(
		mongo_client=FakeMongoClient(documents),
		object_storage=SimpleNamespace(s3_client=FakeS3Client()),
		config={"mongodb": {"database": "test"}},
		vertical_loader=vertical_loader,
	)

	result = gate.validate_and_route(make_message(vertical=""))

	assert result.action == "process"
	assert vertical_loader.requested_verticals == ["all"]
	assert documents.updates[-1][1]["$set"]["status"] == "processing"


def test_gate_check_dry_run_does_not_mark_processing():
	documents = FakeDocumentsCollection()
	gate = DocumentGate(
		mongo_client=FakeMongoClient(documents),
		object_storage=SimpleNamespace(s3_client=FakeS3Client()),
		config={"mongodb": {"database": "test"}},
		vertical_loader=RecordingVerticalLoader(),
	)

	result = gate.validate_and_route(make_message(vertical="all"), mark_processing=False)

	assert result.action == "process"
	assert documents.updates == []
