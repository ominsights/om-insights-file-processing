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

    # ✅ Prevent multiple handlers in AWS Lambda environment
    if len(logger.handlers) == 0:
        log_level = os.getenv("LOG_LEVEL", "INFO").upper()
        logger.setLevel(getattr(logging, log_level, logging.INFO))

        # ✅ Add handler
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(logger.level)

        if "AWS_LAMBDA_FUNCTION_NAME" in os.environ:
            console_handler.setFormatter(CustomJSONFormatter())  # JSON format for AWS Lambda
        else:
            console_handler.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))  # Local format

        logger.addHandler(console_handler)

    return logger