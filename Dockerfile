# ----------------------------------------------------------------
# Stage 1: BUILD (Compilation / Dependencies)
# ----------------------------------------------------------------
FROM public.ecr.aws/lambda/python:3.9 as build

WORKDIR /build

# Copy dependencies first to enable Docker caching
COPY requirements.txt /tmp/requirements.txt

# Install dependencies into /lambda_dependencies
RUN pip install --no-cache-dir --target /lambda_dependencies -r /tmp/requirements.txt

# ----------------------------------------------------------------
# Stage 2: RUNTIME (Final Minimal Image)
# ----------------------------------------------------------------
FROM public.ecr.aws/lambda/python:3.9

WORKDIR /var/task

# Copy only installed dependencies
COPY --from=build /lambda_dependencies /var/task/

# Copy application code last
COPY file_processor/ /var/task/file_processor/

# Set entry point for AWS Lambda
ENTRYPOINT ["python", "-m", "awslambdaric"]
CMD ["file_processor.src.routing_lambda.main_router_lambda.lambda_handler"]