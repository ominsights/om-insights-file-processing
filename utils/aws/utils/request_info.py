"""Request information utilities for Om Insights."""

import uuid

class APIRequestInfo:
    """
    Class to extract and manage API request information from Lambda events.
    """
    
    def __init__(self, event):
        """
        Initialize with Lambda event.
        
        :param event: AWS Lambda event dictionary
        """
        self.event = event
        self.headers = event.get('headers', {}) or {}
        self.path = event.get('path', '')
        self.http_method = event.get('httpMethod', '')
        self.query_params = event.get('queryStringParameters', {}) or {}
        self.path_params = event.get('pathParameters', {}) or {}
        self.body = event.get('body', '')
        self.correlation_id = self._get_correlation_id()
        
    def _get_correlation_id(self):
        """
        Get or generate a correlation ID for the request.
        
        :return: Correlation ID string
        """
        # Check if correlation ID is in headers
        if self.headers and 'om-correlation-id' in self.headers:
            return self.headers['om-correlation-id']
        
        # Generate a new correlation ID if not found
        return str(uuid.uuid4())
    
    def get_header_value(self, header_name, default=None):
        """
        Get a header value case-insensitively.
        
        :param header_name: Header name to look for
        :param default: Default value if header not found
        :return: Header value or default
        """
        if not self.headers:
            return default
            
        # Try exact match first
        if header_name in self.headers:
            return self.headers[header_name]
            
        # Try case-insensitive match
        header_name_lower = header_name.lower()
        for key, value in self.headers.items():
            if key.lower() == header_name_lower:
                return value
                
        return default