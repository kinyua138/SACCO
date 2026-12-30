# Docker Deployment

For a LAN or self-hosted server:

```bash
cp .env.example .env
```

Replace every placeholder in `.env`, then run:

```bash
docker compose -f backend/docker-compose.yml up --build -d
docker compose -f backend/docker-compose.yml exec web python manage.py createsuperuser
docker compose ps
```

PostgreSQL and Redis remain private on the Compose network. Configure HTTPS through a reverse proxy before exposing port 8000 publicly.

Stop services:

```bash
docker compose down
```

Preserve the named volumes `postgres_data`, `redis_data`, and `sacco_media`; `docker compose down -v` deletes them.
