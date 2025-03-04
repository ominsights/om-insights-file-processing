# Stage 1: Use a temporary lightweight image to install dependencies
FROM python:3.9-slim AS build

WORKDIR /app

# Install dependencies in a separate directory
COPY requirements-prod.txt .
RUN pip install --no-cache-dir --target /lambda_dependencies -r requirements-prod.txt

# Stage 2: Final minimal image
FROM python:3.9-slim

WORKDIR /var/task

# Copy AWS Lambda runtime manually (AWS Lambda runtime doesn't come with slim images)
RUN apt-get update && apt-get install -y \
    libopenblas-dev \
    && rm -rf /var/lib/apt/lists/*

# Copy only necessary dependencies
COPY --from=build /lambda_dependencies /var/task/

# Copy application code (Minimized to avoid copying unnecessary files)
COPY file_processor/ /var/task/file_processor/

# Install AWS Lambda Runtime Interface Client
RUN pip install awslambdaric

# Set correct permissions
RUN chmod 755 /var/task/file_processor/src/routing_lambda/main_router_lambda.py

# Set Python path
ENV PYTHONPATH=/var/task

# Set AWS Lambda entry point
ENTRYPOINT ["python", "-m", "awslambdaric"]
CMD ["file_processor.src.routing_lambda.main_router_lambda.lambda_handler"]