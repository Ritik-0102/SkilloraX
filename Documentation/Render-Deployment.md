# SkilloraX — Render Backend Deployment Guide

This guide covers deploying the SkilloraX Django REST backend (`Backend/`) as a **Render Web Service** connected to **Neon PostgreSQL (`neondb`)** and serving the **Vercel** static frontend (`https://skillora-x.vercel.app`).

The backend configuration uses standard Django, Gunicorn, WhiteNoise, and environment variables, so the same codebase remains portable to AWS EC2 (behind Nginx/ALB) or other Linux WSGI hosts.

---

## 1. Render Web Service Settings

- **Repository:** `https://github.com/Ritik-0102/SkilloraX.git`
- **Branch:** `main`
- **Runtime:** Python (`3.12.8` via `Backend/.python-version` and `PYTHON_VERSION` in `render.yaml`)
- **Root Directory:** `Backend`
- **Build Command:** `./build.sh`
  - Installs `Backend/requirements.txt` (`Django`, `DRF`, `SimpleJWT`, `psycopg`, `razorpay`, `gunicorn`, `whitenoise`, etc.).
  - Runs `python manage.py collectstatic --noinput` into `Backend/staticfiles/` served by WhiteNoise.
  - Note: `./build.sh` intentionally does **not** run `migrate` automatically against Neon; run `python manage.py migrate --noinput` manually or via a one-off/pre-deploy step only when deploying new schema migrations.
- **Start Command:**
  ```bash
  gunicorn config.wsgi:application --bind 0.0.0.0:$PORT --workers 2 --timeout 120
  ```
- **Health Check Path:** `/api/health/`
- **Blueprint Option:** A root `render.yaml` Blueprint is included (`rootDir: Backend`), or you can configure these exact settings manually in the Render Dashboard.

---

## 2. Environment Variables on Render

### Secret Variables (Do Not Commit or Expose to Frontend)

| Variable | Description |
| --- | --- |
| `DJANGO_SECRET_KEY` | Strong unique cryptographic secret key (never use dev fallback) |
| `DATABASE_URL` | Neon PostgreSQL pooled connection string (`postgresql://neondb_owner:...@...-pooler.../neondb?sslmode=require`) |
| `RAZORPAY_KEY_SECRET` | Razorpay API Key Secret (Test Mode key during testing) |
| `RAZORPAY_WEBHOOK_SECRET` | Razorpay Webhook Secret matching the Render webhook endpoint in Razorpay Dashboard |

### Ordinary (Non-Secret) Configuration Variables

| Variable | Recommended Value on Render | Notes |
| --- | --- | --- |
| `PYTHON_VERSION` | `3.12.8` | Matches `Backend/.python-version` |
| `DJANGO_DEBUG` | `False` | Enforces production secret validation & HTTPS settings |
| `DJANGO_SECURE_SSL_REDIRECT` | `True` | Redirects plain HTTP to HTTPS using `HTTP_X_FORWARDED_PROTO` |
| `DJANGO_ALLOWED_HOSTS` | `.onrender.com` (plus custom API domain if any) | `RENDER_EXTERNAL_HOSTNAME` is also added automatically when set by Render |
| `CORS_ALLOWED_ORIGINS` | `https://skillora-x.vercel.app` | Comma-separated origins allowed to send authenticated browser requests |
| `CSRF_TRUSTED_ORIGINS` | `https://skillora-x.vercel.app` | Plus Render origin added automatically from `RENDER_EXTERNAL_HOSTNAME` |
| `DB_SSLMODE` | `require` | Enforces TLS between Render and Neon PostgreSQL |
| `DB_SEARCH_PATH` | `public` | Sets PostgreSQL `search_path` to `public` via `connection_created` signal |
| `DB_CONN_MAX_AGE` | `0` | Recommended for Neon PgBouncer `-pooler` endpoints |
| `USE_SQLITE` | `False` | Ensures SQLite is never used in production |
| `RAZORPAY_KEY_ID` | `rzp_test_...` | Publishable Test Mode Key ID (returned to Checkout frontend) |
| `RAZORPAY_CURRENCY` | `INR` | Default payment currency |
| `RAZORPAY_ENABLED` | `True` | Enables Razorpay checkout & verification endpoints |

---

## 3. Neon PostgreSQL Compatibility Notes

- `Backend/config/settings.py` parses `DATABASE_URL` with `sslmode=require` enabled regardless of `DJANGO_DEBUG`.
- When `-pooler.` is present in `DATABASE_URL`, `CONN_MAX_AGE` defaults to `0` and startup `-c search_path` flags are omitted so Neon's PgBouncer pooler never rejects startup parameters; `Backend/accounts/apps.py` (`AccountsConfig.ready`) executes `SET search_path TO "public";` via Django's `connection_created` signal on PostgreSQL connections.

---

## 4. Vercel Frontend Configuration (After Render URL Exists)

Once the Render Web Service deploys and provides its public HTTPS URL (e.g., `https://<your-service>.onrender.com`):

1. Configure the production API base URL in `Frontend/js/api.js` (`CONFIGURED_PRODUCTION_API_URL`) or add `<meta name="skillorax-api-base-url" content="https://<your-service>.onrender.com">` in the `Frontend/*.html` pages.
2. Redeploy/update the Vercel frontend (`https://skillora-x.vercel.app`).
3. Keep `https://skillora-x.vercel.app` listed in `CORS_ALLOWED_ORIGINS` and `CSRF_TRUSTED_ORIGINS` on Render.

---

## 5. Razorpay Webhook Setup (After Render URL Exists)

1. Open **Razorpay Dashboard → Account & Settings → Webhooks** (Test Mode).
2. Add/update the webhook URL to your live Render HTTPS endpoint:
   ```text
   https://<your-service>.onrender.com/api/payments/webhook/
   ```
3. Set the webhook **Secret** in Razorpay Dashboard to the exact same value configured in Render's `RAZORPAY_WEBHOOK_SECRET` environment variable.
4. Enable events: `payment.authorized`, `payment.captured`, `payment.failed`, and `order.paid`.

---

## 6. Deployment Verification Steps

After Render reports the service live:

1. **Health Check:**
   ```bash
   curl -i https://<your-service>.onrender.com/api/health/
   ```
   Expected `200 OK`: `{"status":"ok","service":"SkilloraX API","database":"connected"}`.
2. **Public Catalog:**
   ```bash
   curl -i https://<your-service>.onrender.com/api/courses/
   ```
3. **Frontend & Auth Flow (`https://skillora-x.vercel.app`):**
   - Verify published courses load cleanly in `index.html` without CORS errors.
   - Test learner login, instructor login (`educator.html` -> My Courses, My Students, Earnings), and Razorpay Test Mode order creation/verification.

---

## 7. Future AWS Portability

Because static assets use WhiteNoise (`STORAGES`), WSGI runs cleanly on Gunicorn (`config.wsgi:application`), proxy SSL uses standard `HTTP_X_FORWARDED_PROTO`, and database/payment credentials come strictly from environment variables, migrating to **AWS EC2 (Nginx + Gunicorn)** or integrating **Amazon S3**, **CloudFront**, **IAM**, and **CloudWatch** requires no Render-specific code changes.
