"""FP-specific SQS record loop helper."""

from collections.abc import Callable
from typing import Any

from file_processor.contracts.record_processor import RecordProcessorProtocol
from shared_layer.lambda_runtime import batch_item_failure


def process_sqs_records(
	records: list[dict[str, Any]],
	processor: RecordProcessorProtocol,
	*,
	should_retry: Callable[[dict[str, Any]], bool],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
	"""Process records and collect partial-batch retry failures."""
	results=[]
	batch_item_failures=[]
	for record in records:
		result=processor.process_record(record)
		results.append(result)
		if should_retry(result):
			batch_item_failures.append(batch_item_failure(record))
	return results, batch_item_failures
