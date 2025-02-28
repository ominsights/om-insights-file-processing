# The Container class is part of the dependency injection setup, using the dependency_injector library.
# It defines how different components of the application are wired together, promoting modularity and testability.

from dependency_injector import containers, providers
from lambda_test_fastApi_ASGI.repository.repository import Repository
from lambda_test_fastApi_ASGI.services.service import Service

class Container(containers.DeclarativeContainer):
    # Wiring configuration specifies which modules should be wired with the container.
    # This allows the container to inject dependencies into these modules automatically.
    wiring_config = containers.WiringConfiguration(modules=["lambda_test_fastApi_ASGI.src.lambda.main"])

    # Define a Singleton provider for the Repository class.
    # This ensures that only one instance of the Repository is created and shared across the application.
    repository = providers.Singleton(Repository)

    # Define a Singleton provider for the Service class, injecting the repository instance.
    # This setup allows the Service to access the Repository, promoting separation of concerns.
    service = providers.Singleton(Service, repository=repository)

# Scaling and Extending the Container Class:
# 1. Additional Services: As the application grows, add more services to the container to manage additional business logic.
# 2. Configuration Management: Use the container to manage configuration settings, making them easily accessible across the application.
# 3. Environment-Specific Configurations: Implement different container configurations for different environments (e.g., development, production).
# 4. Testing: Use the container to inject mock dependencies during testing, improving testability and isolation.
# 5. Modularization: Keep the container modular by grouping related providers, making it easier to manage and extend.