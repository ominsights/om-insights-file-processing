FROM public.ecr.aws/lambda/python:3.11

# Set the working directory
WORKDIR /var/task

# ✅ Copy the whole project (or explicitly copy required dirs)
COPY requirements.txt .
COPY file_processor file_processor
COPY shared_layer shared_layer

# ✅ Install dependencies directly into /var/task (Lambda looks here)
RUN pip install --no-cache-dir -r requirements.txt --target .

# ✅ Add shared_layer and src to PYTHONPATH
ENV PYTHONPATH=ENV PYTHONPATH="/var/task/shared_layer:/var/task/file_processor/src:/var/task"

# Set the Lambda handler
CMD ["file_processor.src.routing_lambda.main_router_lambda.lambda_handler"]
