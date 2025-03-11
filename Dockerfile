# ----------------------------------------------------------------
# Stage 1: BUILD (compilation / heavy deps)
# ----------------------------------------------------------------
FROM python:3.9-slim as build

# 1) Install build tools / system dependencies (if you need to compile libs)
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libopenblas0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /build

# 2) Copy ONLY requirements.txt so Docker can cache this step
COPY requirements.txt requirements.txt

# 3) Install Python dependencies into /lambda_dependencies
RUN pip install --no-cache-dir --target /lambda_dependencies -r requirements.txt

# ✅ Explicitly pre-download and save the SentenceTransformer model
RUN python -c "import sys; sys.path.insert(0, '/lambda_dependencies'); \
    from sentence_transformers import SentenceTransformer; \
    model = SentenceTransformer('all-MiniLM-L6-v2'); \
    model.save('/lambda_dependencies/all-MiniLM-L6-v2')"

# ----------------------------------------------------------------
# Stage 2: RUNTIME (final minimal image)
# ----------------------------------------------------------------
FROM python:3.9-slim

# If runtime needs OpenBLAS, etc.:
RUN apt-get update && apt-get install -y --no-install-recommends \
    libopenblas0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /var/task

# 4) Copy previously installed dependencies from build stage
COPY --from=build /lambda_dependencies /var/task/

# ✅ Copy the pre-downloaded SentenceTransformer model to runtime
COPY --from=build /lambda_dependencies/all-MiniLM-L6-v2 /var/task/all-MiniLM-L6-v2

# 5) Install AWS Lambda Runtime Interface Client
RUN pip install --no-cache-dir awslambdaric

# 6) Copy your *application code* last (so only this step changes on code updates!)
COPY file_processor/ /var/task/file_processor/

# 7) Set permissions, environment, entrypoint, etc.
ENV PYTHONPATH=/var/task
ENTRYPOINT ["python", "-m", "awslambdaric"]
CMD ["file_processor.src.routing_lambda.main_router_lambda.lambda_handler"]