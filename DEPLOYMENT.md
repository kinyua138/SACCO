# SACCO Intelligence Deployment Guide

The application is a Django backend, not a static Netlify website. Netlify may only be used for a separate frontend or custom domain edge configuration. The Django service, PostgreSQL, Redis, Celery worker, static files, and uploaded PDFs must be hosted on a persistent backend platform.

## Root files and directories

- `backend/Dockerfile`: production web image.
- `backend/docker-compose.yml`: local/LAN Docker deployment with PostgreSQL, Redis, web, and worker.
- `backend/render.yaml`: deployable Render Blueprint.
- `.env.example`: variable names only. Never commit a real `.env` file.
- `db.sqlite3`: local development database. Do not upload it to GitHub or production unless an explicit SQLite deployment is intended.
- `media/`: uploaded statements. It must be persistent in production or stored on object storage.
- `staticfiles/`: generated assets. It is recreated by `collectstatic` and should not be committed.

## Required production variables

Set these in the hosting provider, never in source code:

- `DJANGO_SECRET_KEY`: long random secret.
- `DJANGO_DEBUG=false`
- `DJANGO_ALLOWED_HOSTS`: comma-separated production hostnames.
- `DJANGO_CSRF_TRUSTED_ORIGINS`: comma-separated HTTPS origins.
- `DB_ENGINE=django.db.backends.postgresql`
- `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`
- `CELERY_BROKER_URL`
- `SECURE_COOKIES=true`
- `SECURE_SSL_REDIRECT=true`
- `SECURE_HSTS_SECONDS=31536000`
- `SECURE_HSTS_INCLUDE_SUBDOMAINS=true`
- `SECURE_HSTS_PRELOAD=true`
- `MAIL_HOST`, `MAIL_PORT`, `MAIL_HOST_USER`, `MAIL_HOST_PASSWORD`, `MAIL_USE_TLS=true`

## Generate secrets

PowerShell:

```powershell
[Convert]::ToBase64String([Security.Cryptography.RandomNumberGenerator]::GetBytes(64))
```

## Deployment structure

- `deploy/docker/`: Docker or Docker Compose operations.
- `deploy/render/`: Render-specific instructions.
- `deploy/netlify/`: Netlify domain/static/frontend notes only.
- `deploy/azure/`: Azure container/worker options.

## Database migration

The web service start command should run:

```bash
cd backend
python manage.py migrate --noinput
python manage.py collectstatic --noinput
```

Create the first administrator with:

```bash
cd backend
python manage.py createsuperuser
```

## Worker

Run this separately:

```bash
cd backend
celery -A sacco_intelligence worker --loglevel=info --concurrency=2
```

## GitHub upload

Before pushing:

1. Ensure `.env` is excluded.
2. Do not push `db.sqlite3` or `media/` unless the repository is private and a real migration plan explicitly permits it.
3. Set every secret in the hosting dashboard.
4. Use PostgreSQL in production.
5. Configure a persistent disk or object storage for `MEDIA_ROOT`.
