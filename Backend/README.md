# SkilloraX Backend — Authentication, Courses, Curriculum, Learning & Payments

This backend powers SkilloraX's authentication, JWT issuance/rotation/revocation, role-enforced dashboard access, course management lifecycle, curriculum (sections/lessons), free enrollments, learning progress tracking, and **Razorpay Test Mode** paid-course checkout/verification/webhooks using **Django 5.2**, **Django REST Framework**, **Simple JWT**, **`razorpay`**, and **PostgreSQL** (`psycopg`). It does **not** yet implement AWS S3 uploads or Skill DNA.

## Stack
- Python 3.11+ / Django 5.2 (Render Blueprint targets `3.12.8`)
- Django REST Framework & Simple JWT (`token_blacklist`)
- PostgreSQL (`psycopg[binary]`) as the primary database (Neon cloud PostgreSQL via `DATABASE_URL`, local PostgreSQL fallback via `DB_*`)
- SQLite available only via explicit `USE_SQLITE=True` fallback
- `django-cors-headers` for the separate vanilla HTML/CSS/JS frontend
- `gunicorn` & `whitenoise` for production WSGI and static file serving

## 1. Prerequisites & Environment Variables

### Windows PowerShell
```powershell
cd Backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `Backend/.env` (never commit `.env`) and configure:
- `DJANGO_SECRET_KEY` — strong random secret key
- `DB_NAME` — PostgreSQL database name (e.g. `skillorax_db`)
- `DB_USER` — PostgreSQL user (e.g. `postgres`)
- `DB_PASSWORD` — PostgreSQL password
- `DB_HOST` — PostgreSQL host (`localhost` locally)
- `DB_PORT` — PostgreSQL port (`5432`)
- Optional cloud / Neon variables: `DATABASE_URL`, `DB_SSLMODE=require`, `DB_SEARCH_PATH=public`, `DB_CONN_MAX_AGE=0`, `DJANGO_SECURE_SSL_REDIRECT`, `CSRF_TRUSTED_ORIGINS`
- Explicit local fallback only if PostgreSQL is unavailable: `USE_SQLITE=True`
- **Razorpay Test Mode variables** (keep Test Mode and Live Mode credentials separate; never expose secrets to frontend):
  - `RAZORPAY_KEY_ID` — Razorpay Test Key ID (`rzp_test_...`)
  - `RAZORPAY_KEY_SECRET` — Razorpay Test Key Secret
  - `RAZORPAY_WEBHOOK_SECRET` — Razorpay Webhook Secret (must match your Razorpay Dashboard webhook configuration for `POST /api/payments/webhook/`)
  - `RAZORPAY_CURRENCY=INR`
  - `RAZORPAY_ENABLED=True`

## 2. Initialize, Migrate, and Run
Ensure the target PostgreSQL database exists (e.g., `skillorax_db`), then run:
```powershell
python manage.py check
python manage.py showmigrations
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```
API base URL: `http://127.0.0.1:8000`

## 3. Endpoints
- `GET /api/health/` — API health check
- `POST /api/auth/register/` — create `learner` or `instructor` account
- `POST /api/auth/login/` — login with `username` (accepts username or email) and `password`
- `POST /api/auth/refresh/` — rotate refresh token and issue a fresh access token
- `GET /api/auth/me/` — return the authenticated user's profile (`Authorization: Bearer <access>`)
- `POST /api/auth/logout/` — revoke refresh token (blacklist) and bump `token_version` to invalidate active access tokens
- `GET /api/auth/learner/access/` — role-verified learner dashboard access check
- `GET /api/auth/instructor/access/` — role-verified instructor dashboard access check
- `GET /api/auth/admin/access/` — role-verified staff/superuser admin access check
- `GET /api/courses/` — paginated public listing of published courses (`search`, `category`, `difficulty`, `sort`)
- `POST /api/courses/` — instructor creates a course draft
- `GET /api/courses/my-courses/` — instructor's own courses and status counts
- `GET /api/courses/instructor/students/` — instructor's enrolled students, course progress, and enrollment status (supports `?search=`)
- `GET/PATCH/DELETE /api/courses/<id>/` — course detail (public if published; owner/admin otherwise), update/delete eligible draft or rejected courses
- `POST /api/courses/<id>/submit/` — instructor submits draft/rejected course for review
- `GET /api/courses/admin/all/` — admin listing of all courses and stats
- `POST /api/courses/admin/<id>/approve/` — admin approves & publishes a pending course
- `POST /api/courses/admin/<id>/reject/` — admin rejects a pending course with mandatory `rejection_reason`
- `POST /api/courses/admin/<id>/unpublish/` — admin unpublishes a published course back to draft
- `GET /api/courses/<course_id>/curriculum/` — public syllabus (concealing non-preview content) or full curriculum for owner/enrolled/admin
- `GET /api/courses/lessons/<lesson_id>/preview/` — preview lesson endpoint (`403` for non-preview unless enrolled/owner/admin)
- `POST /api/courses/<course_id>/sections/`, `PATCH/DELETE /api/courses/sections/<section_id>/`, `POST /api/courses/sections/reorder/` — instructor section management
- `POST /api/courses/sections/<section_id>/lessons/`, `PATCH/DELETE /api/courses/lessons/<lesson_id>/`, `POST /api/courses/lessons/reorder/` — instructor lesson management
- `POST /api/enrollments/` — free published course enrollment (`402` for paid courses)
- `GET /api/enrollments/my-learning/` — learner's enrolled courses and progress summary
- `GET /api/enrollments/<id>/curriculum/`, `GET /api/enrollments/<id>/lessons/<lesson_id>/`, `POST /api/enrollments/<id>/lessons/<lesson_id>/complete/`, `GET /api/enrollments/<id>/progress/` — course player and progress tracking
- `POST /api/payments/create-order/` — learner creates a Razorpay order for a published paid course (amount computed server-side in paise from PostgreSQL)
- `POST /api/payments/verify/` — verifies HMAC-SHA256 signature, fetches payment from Razorpay, confirms `captured` status/order/amount/currency, and creates enrollment transactionally
- `POST /api/payments/webhook/` — verifies `X-Razorpay-Signature` on raw request body, deduplicates via `RazorpayWebhookEvent.event_id`, and handles `payment.authorized`, `payment.captured`, `payment.failed`, `order.paid`
- `GET /api/payments/my-payments/` — learner's own payment history
- `POST /api/payments/<id>/reconcile/` — safe gateway status refresh for processing (`created`/`authorized`) orders
- `GET /api/payments/instructor/earnings/` — instructor revenue overview (`This Month`, `All Time`, `Pending Payout`, per-course breakdown from captured payments)
- `GET /api/payments/admin/overview/` — admin payment stats (`captured` revenue only, counts, course breakdown, recent transactions)
- `/admin/` — Django Admin

Public registration intentionally cannot create an administrator account. Create an admin with `createsuperuser` and manage users through `/admin/`.

## 4. Tests
```powershell
python manage.py test accounts courses --verbosity=2
```
Note: Running tests against PostgreSQL requires the configured `DB_USER` to have permission to create and drop the temporary `test_<DB_NAME>` database.
