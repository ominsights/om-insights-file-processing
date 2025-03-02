# ✅ Use AWS Lambda base image for Python 3.9 (x86_64)
FROM public.ecr.aws/lambda/python:3.9-x86_64

# ✅ Set working directory to AWS Lambda's execution path
WORKDIR /var/task

# ✅ Install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# ✅ Copy all necessary files while keeping the image lightweight
COPY file_processor/src/geo_region_lambda/main.py ./
# Ensures main.py is in /var/task
COPY file_processor/ ./file_processor/
# Copy full file_processor module

# Set the entry point for AWS Lambda (ModuleName.FunctionName)
CMD ["main.lambda_handler"]