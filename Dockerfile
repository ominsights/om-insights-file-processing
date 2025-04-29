# Stage 1: Build HuggingFace model files
FROM public.ecr.aws/lambda/python:3.11 AS builder

WORKDIR /var/task

# ✅ Copy requirements and install
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt --target .

# ✅ Install transformers to download model
RUN pip install --no-cache-dir transformers --target .

# ✅ Pre-download HuggingFace tokenizer into /opt
RUN mkdir -p /opt/huggingface/bert-base-uncased && \
    printf '%s\n' \
"from transformers import AutoTokenizer" \
"import shutil, os, glob" \
"tokenizer = AutoTokenizer.from_pretrained('bert-base-uncased', cache_dir='/opt/huggingface')" \
"snapshots = glob.glob('/opt/huggingface/models--bert-base-uncased/snapshots/*')" \
"if snapshots:" \
"    snapshot_dir = snapshots[0]" \
"    for file in os.listdir(snapshot_dir):" \
"        shutil.copy(os.path.join(snapshot_dir, file), '/opt/huggingface/bert-base-uncased/')" \
> /tmp/download_and_copy.py && \
    PYTHONPATH=/var/task python3 /tmp/download_and_copy.py && \
    rm /tmp/download_and_copy.py


# Optional: Show what files got downloaded
RUN echo "✅ Final huggingface files:" && ls -lh /opt/huggingface/bert-base-uncased


# ------------------------------------------------------------------------
# Stage 2: Final Lambda Image
FROM public.ecr.aws/lambda/python:3.11

WORKDIR /var/task

# ✅ Copy application code
COPY file_processor file_processor
COPY shared_layer shared_layer
COPY requirements.txt .

# ✅ Install runtime dependencies
RUN pip install --no-cache-dir -r requirements.txt --target .

# ✅ Copy pre-downloaded HuggingFace tokenizer from builder stage
COPY --from=builder /opt/huggingface/bert-base-uncased /opt/huggingface/bert-base-uncased

# ✅ Health check
RUN echo "✅ Checking final /opt/huggingface/bert-base-uncased contents:" && ls -lh /opt/huggingface/bert-base-uncased

# ✅ Set Lambda handler
CMD ["file_processor.src.routing_lambda.main_router_lambda.lambda_handler"]
