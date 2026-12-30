# Render Deployment

1. Push the repository to GitHub.
2. In Render, choose **Blueprint** and select the repository.
3. Render will read `backend/render.yaml` and provision PostgreSQL, Redis, the web service, and the Celery worker.
4. Set `DJANGO_ALLOWED_HOSTS` and `DJANGO_CSRF_TRUSTED_ORIGINS` after each service URL is known.
5. Configure SMTP variables from the dashboard.
6. Attach a persistent disk to `/app/media` if supported by the chosen plan, or move media to object storage.
7. Open the service URL and create the first superuser through the Render shell.

Required web command:

```bash
cd backend && python manage.py migrate --noinput && python manage.py collectstatic --noinput && gunicorn sacco_intelligence.wsgi:application --bind 0.0.0.0:8000 --workers 2 --timeout 120
```

Required worker command:

```bash
celery -A sacco_intelligence worker --loglevel=info --concurrency=2
```
