# Use AWS Lambda base image for Python 3.9
FROM public.ecr.aws/lambda/python:3.9-x86_64

# Set working directory to /var/task (default Lambda execution path)
WORKDIR /var/task

# Install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy only the necessary files (no hardcoding)
COPY file_processor/src/lambda/ .
# ✅ Ensures main.py is copied to /var/task

# Set the entry point for AWS Lambda (ModuleName.FunctionName)
CMD ["main.lambda_handler"]