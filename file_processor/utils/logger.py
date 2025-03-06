import logging
import os
import json
import sys

class CustomJSONFormatter(logging.Formatter):
    """Custom logging formatter for AWS Lambda (CloudWatch compatible)."""

    def format(self, record):
        log_record = {
            "timestamp": self.formatTime(record, datefmt="%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "message": record.getMessage(),
            "module": record.module,
            "function": record.funcName,
        }
        if record.exc_info:
            log_record["exception"] = self.formatException(record.exc_info)
        return json.dumps(log_record)

def get_logger(name):
    """Configure a logger that works in both Local and AWS Lambda environments."""
    logger = logging.getLogger(name)
    logger.setLevel(os.getenv("LOG_LEVEL", "INFO").upper())

    # ✅ Remove existing handlers only if they exist
    if logger.hasHandlers():
        for handler in logger.handlers[:]:  # Iterate over a copy of handlers
            logger.removeHandler(handler)

    # ✅ Add new handler
    console_handler = logging.StreamHandler(sys.stdout)

    if "AWS_LAMBDA_FUNCTION_NAME" in os.environ:
        console_handler.setFormatter(CustomJSONFormatter())  # JSON logs for AWS
    else:
        console_handler.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))  # Local format

    logger.addHandler(console_handler)
    return logger