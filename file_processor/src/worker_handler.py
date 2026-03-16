# file_processor/src/worker_handler.py
"""
Worker Lambda — THIN handler, delegates to WorkerService.

Only responsible for:
  - Container init (cold start)
  - SQS event → records extraction
  - Batch item failures (SQS partial retry contract)
  - Calling WorkerService.process_record() for each record

All business logic lives in services/worker_service.py.
"""
from dependency_injector.wiring import inject, Provide

from file_processor.di.worker_container import WorkerContainer, validate_worker_configuration
from file_processor.services.worker_service import WorkerService
from shared_layer.logging import StructuredLogger

# ── Module-level init (runs once per Lambda cold start) ─────────────────────
container=WorkerContainer()
validate_worker_configuration(container)
container.wire(modules=[__name__])

logger=StructuredLogger.get_logger("worker-lambda")


@inject
def lambda_handler(event, context, worker_service: WorkerService = Provide[WorkerContainer.worker_service]):
	"""Worker Lambda — processes documents through the full pipeline."""
	records=event.get("Records", [])
	logger.info("Worker Lambda invoked", component="WorkerLambda", record_count=len(records))
	
	if not records:
		return {"status": "NoRecords", "batchItemFailures": []}
	
	results=[]
	batch_item_failures=[]
	
	for record in records:
		result=worker_service.process_record(record)
		results.append(result)
		
		if result.get("status")=="failed" and result.get("retryable", False):
			batch_item_failures.append({"itemIdentifier": record.get("messageId")})
	
	successful=sum(1 for r in results if r.get("status")=="completed")
	failed=sum(1 for r in results if r.get("status")=="failed")
	
	logger.info("Worker Lambda complete", component="WorkerLambda", total=len(results), successful=successful,
				failed=failed)
	
	return {"status": "Completed", "records_processed": len(results), "successful": successful, "failed": failed,
			"batchItemFailures": batch_item_failures}