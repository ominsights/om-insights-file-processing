import json

from file_processor.models.document import DocumentProcessingResult
from file_processor.services.worker_service import WorkerService


class ReturningProcessor:
	def __init__(self, result):
		self.result = result

	def process(self, _context):
		return self.result


def make_record():
	return {
		"messageId": "msg_1",
		"body": json.dumps(
			{
				"document_id": "doc_1",
				"user_id": "user_1",
				"business_id": "biz_1",
				"filename": "contract.pdf",
				"mime_type": "application/pdf",
				"s3_bucket": "documents",
				"s3_key": "documents/biz_1/doc_1.pdf",
				"file_size": 128,
				"vertical": "all",
			}
		),
	}


def test_worker_classifies_failed_pipeline_result_as_retryable_when_transient():
	service = WorkerService(
		ReturningProcessor(
			DocumentProcessingResult(
				document_id="doc_1",
				user_id="user_1",
				filename="contract.pdf",
				chunks_count=0,
				status="failed",
				error_message="MongoDB connection timeout",
			)
		)
	)

	result = service.process_record(make_record())

	assert result["status"] == "failed"
	assert result["retryable"] is True
	assert result["reason"] == "MongoDB connection timeout"


def test_worker_classifies_failed_pipeline_result_as_non_retryable_when_document_content_invalid():
	service = WorkerService(
		ReturningProcessor(
			DocumentProcessingResult(
				document_id="doc_1",
				user_id="user_1",
				filename="contract.pdf",
				chunks_count=0,
				status="failed",
				error_message="Parser returned empty text",
			)
		)
	)

	result = service.process_record(make_record())

	assert result["status"] == "failed"
	assert result["retryable"] is False
	assert result["reason"] == "Parser returned empty text"
