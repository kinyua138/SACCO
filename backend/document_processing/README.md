# Local document processing

Install the Python dependencies from the repository root:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

The web application and Celery worker use Redis. For native Windows hosting, configure a local Redis service at `127.0.0.1:6379`, then run the worker in a separate PowerShell window:

```powershell
.\.venv\Scripts\celery.exe -A sacco_intelligence worker --pool=solo --loglevel=info
```

For development, run Django in another window:

```powershell
.\.venv\Scripts\python.exe manage.py runserver
```

For native Windows LAN hosting, set `DJANGO_DEBUG=false`, collect static files, and use Waitress:

```powershell
$env:DJANGO_DEBUG = "false"
.\.venv\Scripts\python.exe manage.py collectstatic --noinput
.\.venv\Scripts\waitress-serve.exe --listen=0.0.0.0:8000 sacco_intelligence.wsgi:application
```

Digital PDF text extraction runs locally through PyMuPDF. Scanned pages require a local Tesseract installation with English language data and its executable available on the worker's `PATH`. If Tesseract is unavailable, pages without selectable text are retained with `OCR required` status and the statement is marked `Needs review`; no external OCR service is contacted.

SQLite is the default for local development. To use PostgreSQL, set `DB_ENGINE=django.db.backends.postgresql`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, and `DB_PORT` in the server environment before running migrations. Keep the password in the operating system's secret store rather than in source control.

## Docker Compose deployment

Docker Compose starts PostgreSQL, Redis, the Django web service, and a Celery worker. The application image installs Tesseract and its English language data locally.

1. Install Docker Desktop and start its Linux container engine.
2. Copy `.env.example` to `.env` and replace both secret placeholders with long random values. Add the server's LAN hostname or IP to `DJANGO_ALLOWED_HOSTS` and its `http://` or `https://` origin to `DJANGO_CSRF_TRUSTED_ORIGINS`.
3. From the repository root, run `docker compose up --build -d`.
4. Create the first administrator with `docker compose exec web python manage.py createsuperuser`.
5. Check service health with `docker compose ps` and worker logs with `docker compose logs -f worker`.

The Compose setup exposes only the web port; PostgreSQL and Redis remain on the private Compose network. For office use, allow port 8000 only on the trusted LAN and put the app behind an HTTPS reverse proxy before setting `SECURE_COOKIES=true`. Docker images and OS packages must be preloaded for a fully offline first installation; the first build otherwise needs access to the configured package registries.