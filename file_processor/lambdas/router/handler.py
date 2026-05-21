"""Router Lambda handler."""

from file_processor.bootstrap.validation import validate_router_configuration
from file_processor.lambdas.common.sqs_record_loop import process_sqs_records
from file_processor.lambdas.router.container import RouterContainer
from shared_layer.lambda_runtime import lambda_observer, records_from_event
from shared_layer.logging import StructuredLogger

container = RouterContainer()
validate_router_configuration(container)
logger = StructuredLogger.get_logger("router-lambda")


@lambda_observer(component="RouterLambda", service="router-lambda")
def lambda_handler(event, context):
	"""Validate input SQS messages and forward accepted work to Worker FIFO."""
	router_service = container.router_service()
	records = records_from_event(event)
	logger.info("Router Lambda invoked", record_count=len(records))

	if not records:
		return {"status": "NoRecords", "batchItemFailures": []}

	results, batch_item_failures = process_sqs_records(
		records,
		router_service,
		should_retry=lambda result: result.get("status") == "error" and result.get("retryable", False),
	)

	forwarded = sum(1 for result in results if result.get("status") == "forwarded")
	rejected = sum(1 for result in results if result.get("status") in ("rejected", "skipped"))
	logger.info("Router Lambda complete", total=len(results), forwarded=forwarded, rejected=rejected)

	return {
		"status": "Completed",
		"records_processed": len(results),
		"forwarded": forwarded,
		"rejected": rejected,
		"batchItemFailures": batch_item_failures,
	}
