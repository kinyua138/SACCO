# Netlify Hosting Boundary

Netlify is suitable for DNS or a separate static frontend. It does not provide a persistent Django process, PostgreSQL, Redis, Celery worker, or writable statement/media volume.

Do not point Netlify at this repository and expect `manage.py` or Gunicorn to run. Deploy Django to Render, Railway, Azure Container Apps, Azure App Service, or a VM, then use Netlify only for custom-domain/CDN configuration.

If a Netlify frontend is later added, set the backend URL in a frontend environment variable and configure a proxy to the Django HTTPS hostname. Never expose database, Redis, SMTP, or Django secret variables to Netlify browser bundles.
