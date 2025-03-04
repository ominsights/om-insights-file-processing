# Stage 1: Use a temporary image to install dependencies
FROM public.ecr.aws/lambda/python:3.9 AS build

WORKDIR /app

# Copy only requirements.txt first to leverage Docker layer caching
COPY requirements.txt .

# Install dependencies in a temporary folder
RUN pip install --no-cache-dir --target /opt/python -r requirements.txt

# Stage 2: Final image (minimal size)
FROM public.ecr.aws/lambda/python:3.9

WORKDIR /var/task

# Copy installed dependencies from the build stage
COPY --from=build /opt/python /opt/python

# Copy the necessary source code
COPY file_processor/ /var/task/file_processor/

# Ensure the correct entry point for AWS Lambda
CMD ["file_processor.src.routing_lambda.main_router_lambda.lambda_handler"]