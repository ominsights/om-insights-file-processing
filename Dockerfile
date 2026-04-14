# ----------------------------------------------------------------
# Build context: Om_Projects/ workspace root (CDK uses from_image_asset)
# Always build for x86_64 (Lambda default) regardless of host architecture.
# ----------------------------------------------------------------
FROM --platform=linux/amd64 python:3.11-slim AS build

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libopenblas0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /build

# Copy from workspace-root context paths
COPY om-insights-file-processing/requirements.txt .
COPY ominsights-shared /build/ominsights-shared

# Install ominsights-shared first, then install main deps
# Explicitly exclude llama-index-core's torch transitive pulls by pinning
RUN pip install --no-cache-dir /build/ominsights-shared && \
    grep -Ev '^\s*($|#|-e \.\./ominsights-shared|pytest|aws-cdk-lib|constructs>=10)' requirements.txt > /tmp/runtime-reqs.txt && \
    pip install --no-cache-dir --target /lambda_dependencies -r /tmp/runtime-reqs.txt && \
    # Strip torch + nvidia CUDA — not needed at inference time with Bedrock
    pip uninstall -y torch torchvision torchaudio 2>/dev/null || true && \
    find /lambda_dependencies -name "*.dist-info" -path "*torch*" -exec rm -rf {} + 2>/dev/null || true && \
    find /lambda_dependencies -name "*.dist-info" -path "*nvidia*" -exec rm -rf {} + 2>/dev/null || true && \
    find /lambda_dependencies -path "*torch*" -name "*.so" -delete 2>/dev/null || true

# ----------------------------------------------------------------
FROM --platform=linux/amd64 python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    libopenblas0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /var/task

COPY --from=build /lambda_dependencies /var/task/
COPY --from=build /build/ominsights-shared /var/task/ominsights-shared/

RUN pip install --no-cache-dir awslambdaric && \
    pip install --no-cache-dir /var/task/ominsights-shared && \
    rm -rf /var/task/ominsights-shared

# Copy application code last (best cached layer)
COPY om-insights-file-processing/file_processor /var/task/file_processor/

ENV PYTHONPATH=/var/task
ENTRYPOINT ["python", "-m", "awslambdaric"]
CMD ["file_processor.src.worker_handler.lambda_handler"]