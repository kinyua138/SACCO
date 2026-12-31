# SACCO Intelligence Frontend

This Django application is server-rendered. The frontend sources currently live in:

- `templates/`: HTML/Django templates
- `static/css/`: application styles
- `static/js/`: browser behavior

They are served by Django and WhiteNoise. There is currently no separate React, Vue, or Next.js frontend project.

## Netlify boundary

Netlify can host a separate static frontend or custom domain edge, but it cannot run Django, PostgreSQL, Redis, Celery, PDF processing, or writable media storage.

For Netlify to proxy this existing app, deploy the Django backend first and set a real HTTPS backend origin. Then add a Netlify redirect configuration in this folder or in a separate Netlify frontend repository.

Ready proxy configuration:

```toml
[[redirects]]
  from = "/*"
  to = "https://sacco-7d09.onrender.com/:splat"
  status = 200
  force = true
```

Deploy the `frontend/` directory on Netlify using `netlify.toml.example`, or copy it to `netlify.toml`. PostgreSQL, Redis, Celery, PDF processing, media, and Django sessions remain on Render. The configured proxy domain is `sacco254.netlify.app`; to change it, update `DJANGO_ALLOWED_HOSTS` and `DJANGO_CSRF_TRUSTED_ORIGINS` on Render and the redirect destination in `frontend/netlify.toml`.

Do not publish secrets or database variables in Netlify build variables or browser JavaScript.

## Frontend build assets

At production runtime, Django should run:

```bash
python manage.py collectstatic --noinput
```

The generated `staticfiles/` directory must not be committed.

## Current UI structure

- Login page: `templates/accounts/login.html`
- Shared navigation: `templates/base.html`
- Main CSS: `static/css/app.css`
- Premium UI: `static/css/premium.css`
- Workflow CSS: `static/css/workflows.css`
- Browser behavior: `static/js/app.js`
