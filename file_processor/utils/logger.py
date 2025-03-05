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

    # ✅ Prevent duplicate handlers (IMPORTANT for both local & Lambda)
    if logger.hasHandlers():
        return logger

    # Set log level (default: INFO, can be overridden via environment variable)
    log_level = os.getenv("LOG_LEVEL", "INFO").upper()
    logger.setLevel(getattr(logging, log_level, logging.INFO))

    # ✅ Detect if running in AWS Lambda
    is_lambda = "AWS_LAMBDA_FUNCTION_NAME" in os.environ

    # ✅ Console handler
    console_handler = logging.StreamHandler(sys.stdout)

    if is_lambda:
        # 🔥 Use JSON format for AWS Lambda (CloudWatch-friendly logs)
        console_handler.setFormatter(CustomJSONFormatter())
    else:
        # 🔥 Use a readable format for local development
        log_format = "%(asctime)s - %(levelname)s - %(name)s - %(message)s"
        console_handler.setFormatter(logging.Formatter(log_format))

    logger.addHandler(console_handler)

    return logger