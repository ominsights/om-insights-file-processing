from dependency_injector import containers, providers
from file_processor.repository.repository import Repository
from file_processor.services.service import Service
from file_processor.services.file_processor_service import FileProcessorService
import boto3

class Container(containers.DeclarativeContainer):
    # Wiring configuration specifies which modules should be wired with the container.
    # This allows the container to inject dependencies into these modules automatically.
    wiring_config = containers.WiringConfiguration(modules=["file_processor.src.lambda.main"])

    # External dependencies
    config = providers.Configuration()
    
    # AWS clients
    s3_client = providers.Factory(boto3.client, 's3')
    
    # Define a Singleton provider for the Repository class.
    # This ensures that only one instance of the Repository is created and shared across the application.
    repository = providers.Singleton(Repository)

    # Define a Singleton provider for the Service class, injecting the repository instance.
    # This setup allows the Service to access the Repository, promoting separation of concerns.
    service = providers.Singleton(Service, repository=repository)
    
    # File processor service
    file_processor_service = providers.Singleton(
        FileProcessorService,
        s3_client=s3_client,
        repository=repository
    )
# Scaling and Extending the Container Class:
# 1. Additional Services: As the application grows, add more services to the container to manage additional business logic.
# 2. Configuration Management: Use the container to manage configuration settings, making them easily accessible across the application.
# 3. Environment-Specific Configurations: Implement different container configurations for different environments (e.g., development, production).
# 4. Testing: Use the container to inject mock dependencies during testing, improving testability and isolation.
# 5. Modularization: Keep the container modular by grouping related providers, making it easier to manage and extend.