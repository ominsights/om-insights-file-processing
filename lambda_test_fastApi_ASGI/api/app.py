from fastapi import FastAPI
from mangum import Mangum

# Change this line
from lambda_test_fastApi_ASGI.api.routes import router

def create_app():
    app = FastAPI()
    app.include_router(router)
    return app

app = create_app()
handler = Mangum(app)

"""
FastAPI Application Module

This module is responsible for creating and configuring the FastAPI application.
It serves as the entry point for the API and sets up the necessary components
for both local development and serverless deployment.

Significance:
1. Application Creation: Defines the main FastAPI application instance.
2. Router Integration: Incorporates API routes defined in the 'routes' module.
3. Serverless Compatibility: Utilizes Mangum to wrap the FastAPI app for AWS Lambda deployment.

Components:
- FastAPI: The main web framework used for building the API.
- Mangum: An ASGI adapter for using FastAPI with AWS Lambda and API Gateway.
- Router: Imported from 'routes.py', contains all the API endpoints.

Usage:
1. For local development:
   - Run this file directly to start the FastAPI server.
2. For serverless deployment:
   - The 'handler' object is used as the Lambda function entry point.

Future Enhancements:
1. Middleware Integration:
   - Add middleware for cross-origin resource sharing (CORS), authentication, etc.
   Example:
   from fastapi.middleware.cors import CORSMiddleware
   app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

2. Database Connection:
   - Initialize database connections or ORM setup.
   Example:
   from database import engine
   from models import Base
   Base.metadata.create_all(bind=engine)

3. Application Events:
   - Add startup and shutdown events for resource management.
   Example:
   @app.on_event("startup")
   async def startup_event():
       # Initialize resources, connect to databases, etc.

   @app.on_event("shutdown")
   async def shutdown_event():
       # Clean up resources, close connections, etc.

4. Configuration Management:
   - Implement configuration loading from environment variables or config files.
   Example:
   from config import Settings
   settings = Settings()
   app = FastAPI(title=settings.app_name, version=settings.app_version)

5. Logging Setup:
   - Configure logging for the application.
   Example:
   import logging
   logging.basicConfig(level=logging.INFO)
   logger = logging.getLogger(__name__)

6. Health Check Endpoint:
   - Add a simple health check endpoint for monitoring.
   Example:
   @app.get("/health")
   async def health_check():
       return {"status": "healthy"}

Note:
- Ensure that all necessary dependencies are installed and properly imported.
- When adding new features or endpoints, update the 'routes.py' file and include
  any new routers in the 'create_app' function.
- For serverless deployments, make sure the 'handler' is properly referenced in
  your serverless configuration (e.g., AWS SAM template or Serverless Framework config).
"""