"""API Gateway response utilities for Om Insights."""

import json
import gzip
import base64
from typing import Dict, Any, Optional, Union

from file_processor.om_core.utils.logging.logger import Logger

logger = Logger()

def response(
    body: Union[Dict[str, Any], str, list],
    status_code: int = 200,
    custom_headers: Optional[Dict[str, str]] = None,
    should_compress: bool = False
) -> Dict[str, Any]:
    """
    Create a standardized API Gateway response.
    
    :param body: Response body (dictionary, string, or list)
    :param status_code: HTTP status code
    :param custom_headers: Custom HTTP headers
    :param should_compress: Whether to compress the response body with gzip
    :return: API Gateway response dictionary
    """
    headers = {
        'Content-Type': 'application/json',
        'Access-Control-Allow-Origin': '*',  # For CORS support
        'Access-Control-Allow-Headers': 'Content-Type,X-Amz-Date,Authorization,X-Api-Key,X-Amz-Security-Token,Om-correlation-id',
        'Access-Control-Allow-Methods': 'GET,POST,PUT,DELETE,OPTIONS'
    }
    
    # Add custom headers if provided
    if custom_headers:
        headers.update(custom_headers)
    
    # Convert body to JSON string if it's a dictionary or list
    if isinstance(body, (dict, list)):
        body = json.dumps(body)
    
    response_dict = {
        'statusCode': status_code,
        'headers': headers,
        'body': body
    }
    
    # Compress response if requested
    if should_compress and isinstance(body, str):
        try:
            compressed_body = gzip.compress(body.encode('utf-8'))
            base64_body = base64.b64encode(compressed_body).decode('utf-8')
            
            response_dict['body'] = base64_body
            response_dict['isBase64Encoded'] = True
            response_dict['headers']['Content-Encoding'] = 'gzip'
            
            logger.debug("Response compressed with gzip")
        except Exception as e:
            logger.error(f"Error compressing response: {str(e)}", exc_info=True)
            # Fall back to uncompressed response
    
    return response_dict