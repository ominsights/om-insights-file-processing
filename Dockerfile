# ✅ Use AWS Lambda base image for Python 3.9 (x86_64)
FROM public.ecr.aws/lambda/python:3.9-x86_64

# ✅ Set working directory to AWS Lambda's execution path
WORKDIR /var/task

# ✅ Install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# ✅ Copy the entire file_processor module with its package structure
COPY file_processor/ /var/task/file_processor/

# ✅ Ensure the main entry point is properly referenced
CMD ["file_processor.src.geo_region_lambda.main.lambda_handler"]