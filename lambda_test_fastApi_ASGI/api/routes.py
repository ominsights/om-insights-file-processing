from fastapi import APIRouter, Depends, HTTPException
from dependency_injector.wiring import inject, Provide
from lambda_test_fastApi_ASGI.dependency_injection.container import Container
from lambda_test_fastApi_ASGI.services.service import Service
from lambda_test_fastApi_ASGI.models.item import Item, ItemCreate
from typing import List

router = APIRouter()

@router.get("/", summary="Root endpoint", tags=["General"])
async def root():
    """
    Root endpoint that returns a welcome message.
    
    Returns:
        dict: A dictionary containing a welcome message.
    """
    return {"message": "Welcome to the API"}

@router.get("/process", summary="Process data", tags=["Data Processing"])
@inject
async def process_data(
    service: Service = Depends(Provide[Container.service])
):
    """
    Endpoint to process data using the injected service.
    
    Args:
        service (Service): Injected Service instance.
    
    Returns:
        dict: A dictionary containing the processing result.
    """
    try:
        result = service.process()
        return {"message": result}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/items/{item_id}", summary="Get an item", response_model=Item, tags=["Items"])
@inject
async def get_item(
    item_id: str,
    service: Service = Depends(Provide[Container.service])
):
    """
    Retrieve an item by its ID.
    
    Args:
        item_id (str): The ID of the item to retrieve.
        service (Service): Injected Service instance.
    
    Returns:
        Item: The retrieved item.
    
    Raises:
        HTTPException: If the item is not found.
    """
    try:
        item = service.get_item(item_id)
        if item is None:
            raise HTTPException(status_code=404, detail="Item not found")
        return item
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/items", summary="Create an item", response_model=Item, tags=["Items"])
@inject
async def create_item(
    item: ItemCreate,
    service: Service = Depends(Provide[Container.service])
):
    """
    Create a new item.
    
    Args:
        item (ItemCreate): The item data to create.
        service (Service): Injected Service instance.
    
    Returns:
        Item: The created item.
    
    Raises:
        HTTPException: If there's an error creating the item.
    """
    try:
        created_item = service.create_item(item)
        return created_item
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/items", summary="List all items", response_model=List[Item], tags=["Items"])
@inject
async def list_items(
    skip: int = 0,
    limit: int = 100,
    service: Service = Depends(Provide[Container.service])
):
    """
    List all items with pagination.
    
    Args:
        skip (int): Number of items to skip (for pagination).
        limit (int): Maximum number of items to return (for pagination).
        service (Service): Injected Service instance.
    
    Returns:
        List[Item]: A list of items.
    """
    try:
        items = service.list_items(skip=skip, limit=limit)
        return items
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

"""
API Routes Module

This module defines the API routes for the FastAPI application. It includes endpoints
for various operations such as data processing, item management, and general information.

Usage:
1. Import this module in the main FastAPI application file.
2. Include the router in the FastAPI app using `app.include_router(router)`.
3. Ensure that the dependency injection container is properly set up and wired.
4. Implement the corresponding service methods in the `Service` class.

Components:
- APIRouter: FastAPI router for organizing routes
- Dependency Injection: Using `inject` and `Provide` for service injection
- Service Layer: Utilizing the `Service` class for business logic
- Data Models: Using Pydantic models (Item, ItemCreate) for request/response schemas

Endpoints:
1. Root ("/"):
   - GET: Returns a welcome message
2. Process Data ("/process"):
   - GET: Processes data using the injected service
3. Get Item ("/items/{item_id}"):
   - GET: Retrieves an item by its ID
4. Create Item ("/items"):
   - POST: Creates a new item
5. List Items ("/items"):
   - GET: Lists all items with pagination support

Note:
- Error handling is implemented using HTTPException.
- Pagination is implemented for the list_items endpoint.

Future Enhancements:
- Add authentication and authorization mechanisms.
- Implement more advanced filtering and sorting options for the list endpoint.
- Add update and delete operations for items.
- Implement caching mechanisms for frequently accessed data.
- Add rate limiting to prevent API abuse.
"""