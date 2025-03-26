"""Execution context for Om Insights."""

class ExecutionContext:
    """
    Execution context for Om Insights.
    Stores contextual information for the current execution, such as authentication context.
    """
    _instance = None
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(ExecutionContext, cls).__new__(cls)
            cls._instance._auth_context = None
        return cls._instance
    
    def set_auth_context(self, auth_context):
        """
        Set the authentication context.
        
        :param auth_context: Authentication context object
        """
        self._auth_context = auth_context
        
    def get_auth_context(self):
        """
        Get the authentication context.
        
        :return: Authentication context object
        """
        return self._auth_context