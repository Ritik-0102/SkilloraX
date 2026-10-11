# SkilloraX Backend — Authentication Foundation

This is the first backend milestone for SkilloraX. It provides account registration, login, JWT access/refresh tokens, a current-user endpoint, health check, Django admin, and a starter test suite. It does **not** yet implement courses, AWS S3 uploads, payments, enrollments, or Skill DNA.

## Stack
- Python / Django
- Django REST Framework
- Simple JWT
- PostgreSQL in deployment; SQLite by default for easy local setup
- CORS configuration for a separately served vanilla HTML/CSS/JavaScript frontend

## 1. Prerequisites
Install Python 3.11+ (recommended) and create a virtual environment.

### Windows PowerShell
```powershell
cd skillorax-backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` and set a strong `DJANGO_SECRET_KEY` before deployment. For local development, SQLite works without a database URL.

## 2. Initialize and run
```powershell
python manage.py makemigrations accounts
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```
API base URL: `http://127.0.0.1:8000`

## 3. Endpoints
- `GET /api/health/` — API health check
- `POST /api/auth/register/` — create learner/instructor account
- `POST /api/auth/login/` — login with username and password
- `POST /api/auth/refresh/` — refresh an access token
- `GET /api/auth/me/` — return the authenticated profile; send `Authorization: Bearer <access>`
- `POST /api/auth/logout/` — client-side logout reminder; client must discard tokens

### Register JSON
```json
{
  "username": "ritik",
  "email": "ritik@example.com",
  "display_name": "Ritik",
  "role": "learner",
  "password": "Use-A-Strong-Password-123!",
  "password_confirm": "Use-A-Strong-Password-123!"
}
```
`role` can be `learner` or `instructor`. Public registration intentionally cannot create an administrator account. Create an admin with `createsuperuser` and manage users through `/admin/`.

### Login JSON
```json
{"username": "ritik", "password": "Use-A-Strong-Password-123!"}
```

### Login response shape
```json
{
  "message": "Login successful.",
  "user": {
    "id": 1,
    "username": "ritik",
    "email": "ritik@example.com",
    "display_name": "Ritik",
    "role": "learner",
    "date_joined": "..."
  },
  "tokens": {"access": "...", "refresh": "..."}
}
```

## 4. Connect the existing frontend
If opening HTML via VS Code Live Server, its origin is commonly `http://127.0.0.1:5500` or `http://localhost:5500`; both are listed in `.env.example`. If your port differs, add that exact origin to `CORS_ALLOWED_ORIGINS`, then restart Django.

Use `fetch()` to call the API. Example:
```js
const response = await fetch("http://127.0.0.1:8000/api/auth/login/", {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ username, password })
});
const data = await response.json();
if (!response.ok) throw new Error(data.detail || data.non_field_errors?.[0] || "Login failed");
```
Do not store production authentication tokens in `localStorage` without considering XSS risks. This starter returns JWTs in JSON to keep the integration simple for local development; for production, prefer secure HttpOnly cookies with CSRF protection or another carefully reviewed token-storage strategy.

## 5. PostgreSQL
Set `DATABASE_URL` in `.env`, for example:
```text
DATABASE_URL=postgresql://skillorax_user:your_password@localhost:5432/skillorax
```
Create the database/user first. Never commit `.env`.

## 6. Tests
```powershell
python manage.py test
```

## Security and next milestones
- Configure HTTPS, strong secret key, production hosts, secure cookies, logging, backups, and monitoring before production.
- Add email verification and password reset before treating accounts as production-ready.
- Add role-specific permission classes and instructor approval workflow.
- Then build courses, lessons, S3 presigned uploads, enrollments, payment verification, and Skill DNA.
