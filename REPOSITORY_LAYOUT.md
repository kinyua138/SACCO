# Repository Layout

SACCO Intelligence is one Django application with a server-rendered frontend.

```text
SACCO/
├── backend/                 Django source, settings, apps, migrations, Docker, and media
│   ├── manage.py
│   ├── sacco_intelligence/
│   ├── <django apps>/
│   ├── Dockerfile
│   ├── docker-compose.yml
│   └── render.yaml
├── frontend/                Server-rendered HTML, CSS, and JavaScript
│   ├── templates/
│   └── static/
├── deploy/                  Provider-specific deployment guides
├── DEPLOYMENT.md            Complete production guide
└── .env.example             Variable names only
```

## GitHub deployment model

Upload this repository to GitHub. Deploy the Django backend from `backend/`. The frontend assets remain in `frontend/` and are served by Django from `backend/sacco_intelligence/settings.py`.

Do not upload:

- `.env` or backend env files containing real secrets
- `db.sqlite3`
- `media/`
- `staticfiles/`
- uploaded PDFs
- `.venv/`
