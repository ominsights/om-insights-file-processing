# file_processor/src/router_handler.py
"""
Router Lambda — THIN handler, delegates to RouterService.

Only responsible for:
  - Container init (cold start)
  - SQS event → records extraction
  - Batch item failures (SQS partial retry contract)
  - Calling RouterService.process_record() for each record

All business logic lives in services/router_service.py.
"""
from dependency_injector.wiring import inject, Provide

from file_processor.di.router_container import RouterContainer, validate_router_configuration
from file_processor.services.router_service import RouterService
from shared_layer.logging import StructuredLogger

# ── Module-level init (runs once per Lambda cold start) ─────────────────────
container=RouterContainer()
validate_router_configuration(container)
container.wire(modules=[__name__])

logger=StructuredLogger.get_logger("router-lambda")


@inject
def lambda_handler(event, context, router_service: RouterService = Provide[RouterContainer.router_service]):
	"""Router Lambda — validates and routes SQS messages."""
	records=event.get("Records", [])
	logger.info("Router Lambda invoked", component="RouterLambda", record_count=len(records))
	
	if not records:
		return {"status": "NoRecords", "batchItemFailures": []}
	
	results=[]
	batch_item_failures=[]
	
	for record in records:
		result=router_service.process_record(record)
		results.append(result)
		
		if result.get("status")=="error" and result.get("retryable", False):
			batch_item_failures.append({"itemIdentifier": record.get("messageId")})
	
	forwarded=sum(1 for r in results if r.get("status")=="forwarded")
	rejected=sum(1 for r in results if r.get("status") in ("rejected", "skipped"))
	
	logger.info("Router Lambda complete", component="RouterLambda", total=len(results), forwarded=forwarded,
				rejected=rejected)
	
	return {"status": "Completed", "records_processed": len(results), "forwarded": forwarded, "rejected": rejected,
			"batchItemFailures": batch_item_failures}