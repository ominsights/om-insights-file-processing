"""Decorator to handle AWS Lambda events for Om Insights."""

from functools import wraps
from json import JSONDecodeError
from pydantic import BaseModel

from file_processor.om_core.utils.logging.logger import Logger
from file_processor.om_core.utils.exceptions.error_handler import (
    NotFoundError, UnprocessableEntityError, BadRequestError, ConflictError, ForbiddenError, UnauthorizedError,
    InternalServerError, BadGatewayError
)
from file_processor.om_core.utils.aws.apigateway.response import response
from file_processor.om_core.utils.aws.core.execution_context import ExecutionContext
from file_processor.om_core.utils.aws.services.api_config import get_api_config
from file_processor.om_core.utils.aws.utils.request_info import APIRequestInfo
from file_processor.om_core.utils.aws.utils.auth_util import get_auth_context

logger = Logger()


def om_lambda_response(success_status_code: int = 200):
    """
    Decorator to handle AWS Lambda requests and responses for Om Insights.
    If the response is a Pydantic object, it will be converted to a dictionary before serialization.

    :param success_status_code: Default HTTP status code for successful responses.
    :return: Decorated function.
    """

    def decorate(lambda_handler):
        @wraps(lambda_handler)
        def wrapper(event, context):
            should_compress = False
            request_info = APIRequestInfo(event)
            custom_headers = {
                "Om-correlation-id": request_info.correlation_id
            }

            accept_encoding = request_info.get_header_value('accept-encoding')
            logger.debug({"message": "Reading Custom headers", "accept-encoding": accept_encoding})

            if accept_encoding and 'gzip' in accept_encoding:
                should_compress = True

            try:
                # Set authentication context
                auth_context = get_auth_context(event)
                exec_context = ExecutionContext()
                exec_context.set_auth_context(auth_context)

                # Call the Lambda function
                lambda_response = lambda_handler(event, context)

                # Process Pydantic response models
                if isinstance(lambda_response, BaseModel):
                    dto_response: BaseModel = lambda_response
                    exclude_fields, include_fields = get_api_config(request_info)
                    lambda_response = dto_response.model_dump(include=include_fields, exclude=exclude_fields)

                api_response = response(lambda_response, status_code=success_status_code,
                                        custom_headers=custom_headers, should_compress=should_compress)
                logger.debug("Success response generated.")

            except (NotFoundError, UnprocessableEntityError, BadRequestError, ConflictError) as error:
                api_response = response(error.to_dict(), status_code=error.STATUS_CODE, custom_headers=custom_headers)
                logger.debug("Validation error encountered.")

            except (ForbiddenError, UnauthorizedError) as error:
                api_response = response(error.message, status_code=error.STATUS_CODE, custom_headers=custom_headers)
                logger.warning(error.message)

            except (InternalServerError, BadGatewayError) as error:
                logger.error(error, exc_info=True)
                api_response = response(error.message, status_code=error.STATUS_CODE, custom_headers=custom_headers)

            except JSONDecodeError as error:
                logger.error(error, exc_info=True)
                api_response = response("Malformed JSON in request body", status_code=400,
                                        custom_headers=custom_headers)

            except Exception as error:  # Catch-all exception handling
                logger.error(error, exc_info=True)
                api_response = response("Unknown error occurred", status_code=500, custom_headers=custom_headers)

            return api_response

        return wrapper

    return decorate