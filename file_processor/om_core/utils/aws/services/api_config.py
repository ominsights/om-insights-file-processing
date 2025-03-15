"""API configuration utilities for Om Insights."""

from file_processor.om_core.utils.logging.logger import Logger

logger = Logger()

def get_api_config(request_info):
    """
    Get API configuration for the current request.
    This determines which fields to include or exclude in the response.
    
    :param request_info: APIRequestInfo object
    :return: Tuple of (exclude_fields, include_fields)
    """
    try:
        # Get fields parameter from query string
        fields_param = request_info.query_params.get('fields', '')
        
        # If fields parameter is provided, use it to determine which fields to include
        if fields_param:
            include_fields = set(field.strip() for field in fields_param.split(',') if field.strip())
            return None, include_fields if include_fields else None
            
        # Check for exclude parameter
        exclude_param = request_info.query_params.get('exclude', '')
        if exclude_param:
            exclude_fields = set(field.strip() for field in exclude_param.split(',') if field.strip())
            return exclude_fields if exclude_fields else None, None
            
        # Default: no specific include or exclude fields
        return None, None
        
    except Exception as e:
        logger.error(f"Error processing API config: {str(e)}", exc_info=True)
        # Default to no filtering in case of errors
        return None, None