import os
import sys

# Add the parent directory to the sys.path to resolve the imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from mangum import Mangum
from lambda_test_fastApi_ASGI.api.app import app  # Change this line
from fastapi import FastAPI
from lambda_test_fastApi_ASGI.dependency_injection.container import Container
from lambda_test_fastApi_ASGI.api.routes import router

# Lambda handler
handler = Mangum(app)
app = FastAPI()
container = Container()
container.wire(modules=["lambda_test_fastApi_ASGI.api.routes"])
app.include_router(router)
def lambda_handler(event, context):
    return handler(event, context)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8001, reload=True)