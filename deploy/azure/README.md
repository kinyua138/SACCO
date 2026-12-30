# Azure Container Deployment

Use Azure Container Apps or App Service for Containers for the Django web service. Use a separate container job or service for Celery.

Provision:

- Azure Database for PostgreSQL Flexible Server
- Azure Cache for Redis or Azure Managed Redis
- Azure Container Registry
- Azure Container Apps with persistent Azure Files or object storage for media
- Optional Azure Storage account for statement/media object storage

Set the Django variables in Container App secrets or App Service configuration. Use managed identity and Key Vault-backed secrets where possible.

The container image is already built by `Dockerfile`. The web container runs migrations and static collection at startup. The worker container must run `celery -A sacco_intelligence worker --loglevel=info --concurrency=2`.

Do not expose PostgreSQL or Redis publicly. Configure HTTPS origins and allowed hosts for the Azure hostname and custom domain.
