# Deployment Instructions

Start with [root deployment guide](../DEPLOYMENT.md).

Choose a backend:

- `render/`: fastest repository Blueprint setup.
- `docker/`: LAN server or self-hosted Docker deployment.
- `azure/`: Azure container architecture.
- `netlify/`: domain/CDN notes only; not Django hosting.

Never place real secrets in files under these folders. Set them in the provider dashboard or a protected local `.env` file.
