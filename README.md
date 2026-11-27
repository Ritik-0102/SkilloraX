# SkilloraX

**SkilloraX** is a multi-instructor course marketplace platform. Instructors will create and manage courses; learners will discover, purchase, and complete them, with a planned **Skill DNA Passport** feature to track learning activity and recommend next skills.

## Repository Structure

```text
SkilloraX/
├── Backend/                 # Django 5.2 + DRF + Simple JWT + PostgreSQL backend
│   ├── config/              # Django project settings, URLs, WSGI/ASGI
│   ├── accounts/            # Custom User model, auth serializers, views, permissions, tests
│   ├── courses/             # Courses, sections, lessons, enrollments, progress, services, tests
│   ├── manage.py
│   ├── requirements.txt
│   ├── .env.example
│   └── README.md
├── Frontend/                # Static HTML, CSS, JS frontend (deployed on Vercel)
│   ├── js/                  # api.js, auth.js, guards.js
│   ├── index.html
│   ├── educator.html
│   ├── admin.html
│   ├── my-learning.html
│   ├── learning.html
│   ├── logo.jpeg
│   └── README.md
├── Documentation/           # Architecture, schema, API, AWS, and roadmap docs
│   ├── Architecture.md
│   ├── Database-Schema.md
│   ├── AWS-Deployment.md
│   ├── API-Documentation.md
│   └── Project-Roadmap.md
├── .gitignore
└── README.md
```

## Technology Stack

- **Frontend:** Vanilla HTML, CSS, and JavaScript (`Frontend/`), hosted on Vercel (`https://skillora-x.vercel.app/`).
- **Backend:** Python, Django 5.2, Django REST Framework, and `djangorestframework-simplejwt` (`Backend/`).
- **Database:** PostgreSQL (`psycopg`) configured via `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` (or `DATABASE_URL` in cloud deployments); `Backend/db.sqlite3` retained only as an explicit `USE_SQLITE=True` fallback.
- **Planned Cloud Infrastructure (Not Yet Implemented):** AWS (EC2, S3, CloudFront, Lambda, CloudWatch, IAM, Budgets).

## Current Implementation Baseline

- **Frontend (`Frontend/`):** Static pages (`index.html`, `educator.html`, `admin.html`, `my-learning.html`, `learning.html`) with existing branding, orange-and-black theme, `logo.jpeg`, and `Frontend/js/` (`api.js`, `auth.js`, `guards.js`) connected to Django JWT authentication, role-guarded dashboards, curriculum management, free enrollments, **Razorpay Standard Checkout (Test Mode)** for paid courses, payment history/reconciliation, admin payment analytics, and the course player.
- **Backend (`Backend/`):** Django 5.2 API backed by PostgreSQL with `accounts` (custom `User` model, JWT rotation/blacklisting, role checks) and `courses` (course lifecycle, sections, lessons, free & paid enrollments, Razorpay order creation, HMAC signature & captured payment verification, idempotent webhook handling, and server-side progress tracking).
- **Not Yet Implemented:** AWS S3 uploads, Skill DNA engine, email verification, password reset, and production EC2 deployment.

## Local Development

### Backend

1. Open `Backend/` in a terminal.
2. Activate the virtual environment:
   ```powershell
   .\.venv\Scripts\Activate.ps1
   ```
3. Install dependencies from `requirements.txt` if not already installed:
   ```powershell
   pip install -r requirements.txt
   ```
4. Ensure PostgreSQL is running locally and `Backend/.env` (copied from `Backend/.env.example`) sets `DJANGO_SECRET_KEY`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`, plus Razorpay Test Mode keys (`RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`, `RAZORPAY_CURRENCY=INR`, `RAZORPAY_ENABLED=True`).
5. Run checks, migrations, tests, and the development server:
   ```powershell
   python manage.py check
   python manage.py migrate
   python manage.py test accounts courses
   python manage.py runserver
   ```
6. Health endpoint: `http://127.0.0.1:8000/api/health/`

See [Backend/README.md](Backend/README.md) for more setup details.

### Frontend

Serve `Frontend/` directly as static files (for example with VS Code Live Server on port `5500`, which is allowed by default in `CORS_ALLOWED_ORIGINS`). See [Frontend/README.md](Frontend/README.md) for details.

## Security and Repository Hygiene

- Never commit `.env`, `db.sqlite3`, `.venv/`, AWS credentials, Razorpay secrets, or JWTs.
- Public registration (`POST /api/auth/register/`) only allows `learner` or `instructor` roles and never creates admin/staff accounts.
- Keep `Frontend/` deployable as static HTML/CSS/JS without introducing an unwanted build step unless explicitly planned.

## Documentation

- [Architecture](Documentation/Architecture.md)
- [Database Schema](Documentation/Database-Schema.md)
- [API Documentation](Documentation/API-Documentation.md)
- [Render Deployment](Documentation/Render-Deployment.md)
- [AWS Deployment](Documentation/AWS-Deployment.md)
- [Project Roadmap](Documentation/Project-Roadmap.md)
