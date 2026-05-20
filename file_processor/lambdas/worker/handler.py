"""Worker Lambda handler."""

from file_processor.bootstrap.validation import validate_worker_configuration
from file_processor.lambdas.worker.container import WorkerContainer
from shared_layer.lambda_runtime import batch_item_failure, lambda_observer, records_from_event
from shared_layer.logging import StructuredLogger

container = WorkerContainer()
validate_worker_configuration(container)
logger = StructuredLogger.get_logger("worker-lambda")


@lambda_observer(component="WorkerLambda", service="worker-lambda")
def lambda_handler(event, context):
	"""Process Worker FIFO messages through the document pipeline."""
	worker_service = container.worker_service()
	records = records_from_event(event)
	logger.info("Worker Lambda invoked", record_count=len(records))

	if not records:
		return {"status": "NoRecords", "batchItemFailures": []}

	results = []
	batch_item_failures = []
	for record in records:
		result = worker_service.process_record(record)
		results.append(result)
		if result.get("status") == "failed" and result.get("retryable", False):
			batch_item_failures.append(batch_item_failure(record))

	successful = sum(1 for result in results if result.get("status") == "completed")
	failed = sum(1 for result in results if result.get("status") == "failed")
	logger.info("Worker Lambda complete", total=len(results), successful=successful, failed=failed)

	return {
		"status": "Completed",
		"records_processed": len(results),
		"successful": successful,
		"failed": failed,
		"batchItemFailures": batch_item_failures,
	}
