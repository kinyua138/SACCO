# SACCO Intelligence Backend

This folder defines the backend deployment boundary.

The runnable Django source, migrations, settings, database defaults, and Celery app are contained in this folder.

## Deploy this backend to

- Render
- Railway
- Azure Container Apps
- Azure App Service for Containers
- A Linux VM or Docker host

Do not deploy this Django backend to Netlify as a normal Netlify site.

## Included backend files

- `manage.py`
- `requirements.txt`
- `Dockerfile`
- `render.yaml`
- `docker-compose.yml`
- `db.sqlite3` for local development only
- `media/` for local uploads
- `sacco_intelligence/`
- Django app folders

## Required environment variables

Copy variable names from `../.env.example` and set real values in the hosting provider.

Critical variables:

- `DJANGO_SECRET_KEY`
- `DJANGO_DEBUG=false`
- `DJANGO_ALLOWED_HOSTS`
- `DJANGO_CSRF_TRUSTED_ORIGINS`
- `DB_ENGINE=django.db.backends.postgresql`
- `DB_NAME`
- `DB_USER`
- `DB_PASSWORD`
- `DB_HOST`
- `DB_PORT`
- `CELERY_BROKER_URL`
- `SECURE_COOKIES=true`
- `SECURE_SSL_REDIRECT=true`
- `SECURE_HSTS_SECONDS`
- `MAIL_HOST`
- `MAIL_PORT`
- `MAIL_HOST_USER`
- `MAIL_HOST_PASSWORD`

## Build and run

```bash
cd backend
python manage.py migrate --noinput
python manage.py collectstatic --noinput
gunicorn sacco_intelligence.wsgi:application --bind 0.0.0.0:8000 --workers 2 --timeout 120
```

Run Celery separately:

```bash
cd backend
celery -A sacco_intelligence worker --loglevel=info --concurrency=2
```

Create the first administrator:

```bash
cd backend
python manage.py createsuperuser
```

## Production storage

- Use PostgreSQL, not the committed `db.sqlite3` file.
- Mount persistent storage at `MEDIA_ROOT` or use object storage.
- Redis must remain available for Celery.
- PostgreSQL, Redis, and SMTP credentials must stay server-side.
