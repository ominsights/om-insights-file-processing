# Use the ARM64 version of the Lambda Python 3.9 image
FROM public.ecr.aws/lambda/python:3.9-x86_64

# Set working directory to /var/task
WORKDIR /var/task

# Install the function's dependencies
COPY requirements.txt .

# Install dependencies
RUN pip install -r requirements.txt

# Copy the rest of your application's code
COPY lambda_test/src/ .

# Set the CMD to your handler
CMD ["main.lambda_handler"]