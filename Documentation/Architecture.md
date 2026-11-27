# SkilloraX — Architecture

## 1. Current Implementation Status (Milestone 1)

At the current stage, SkilloraX consists of two decoupled parts in the main repository:

1. **Static Frontend (`Frontend/`):**
   - Vanilla HTML, CSS, and JavaScript in `index.html`, `educator.html`, `admin.html`, `my-learning.html`, and `learning.html`, with `logo.jpeg` and `Frontend/js/` (`api.js`, `auth.js`, `guards.js`).
   - Deployed on Vercel at `https://skillora-x.vercel.app/`.
   - Authentication, role-guarded dashboards, course creation/moderation, curriculum editing, free enrollment, **Razorpay Standard Checkout (Test Mode)** for paid courses, My Learning (including payment history and status reconciliation), Admin payment overview, and the lesson player call the Django REST API backed by PostgreSQL.
2. **Django REST Backend (`Backend/`):**
   - Django 5.2 (`config/`) with Django REST Framework, `djangorestframework-simplejwt` (with `token_blacklist`), `django-cors-headers`, `dj-database-url`, `psycopg[binary]`, `razorpay`, and `python-dotenv`.
   - Contains the `accounts` app (custom `User` model, JWT auth, server-side revocation, role checks) and the `courses` app (`Course`, `CourseSection`, `Lesson`, `Enrollment`, `LessonProgress`, `Payment`, `RazorpayWebhookEvent`, curriculum/learning services in `services.py`, Razorpay order/verification/webhook services in `payment_services.py`).
   - Uses **PostgreSQL** (`skillorax_db` locally via `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`, or `DATABASE_URL` in cloud environments). SQLite (`Backend/db.sqlite3`) is retained only as an explicit local fallback (`USE_SQLITE=True`).

> **Note:** AWS S3/CloudFront/Lambda uploads, Skill DNA assessments/recommendations, and production EC2 deployment are **planned** for future milestones and are not implemented yet. Razorpay runs in Test Mode via server-side environment credentials.

---

## 2. Product Roles

- **Learner** (`role="learner"`): Currently can register, authenticate via JWT, and view their profile. Planned: browse/search courses, wishlist, cart, purchase, access enrolled lessons, complete assessments, track progress, review courses, and earn certificates.
- **Instructor** (`role="instructor"`): Currently can register, authenticate via JWT, and view their profile. Planned: maintain instructor profile, create courses/sections/lessons, upload course assets, submit courses for moderation, manage own courses, and inspect enrollment/sales analytics.
- **Administrator** (`is_staff` / `is_superuser`): Currently provisioned only via `manage.py createsuperuser` and managed through Django `/admin/`. Planned: approve instructors, moderate courses, manage users, inspect orders/refunds, and view platform analytics. Public signup must never grant admin privileges.

---

## 3. Target Application Layers

1. **Frontend:** Static HTML/CSS/vanilla JS pages (`Frontend/`) hosted on Vercel, communicating with the Django API over HTTPS.
2. **Backend:** Django REST Framework handling authentication, authorization, validation, course workflows, orders, payments, and signed media access.
3. **Database:** PostgreSQL stores relational application data locally (`DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`) and in cloud deployments (`DATABASE_URL` or `DB_*` with `DB_SSLMODE=require`). Neon or eligible PostgreSQL hosting is used before considering AWS RDS.
4. **Object Storage (Planned):** Private Amazon S3 bucket for videos, PDFs, thumbnails, and generated certificates, accessed via short-lived presigned URLs issued by Django.
5. **Media Delivery (Planned):** CloudFront introduced after the S3 authorization model is verified. Paid course media must remain private/signed.
6. **Event Processing (Planned):** S3 event notifications invoking AWS Lambda for lightweight validation/metadata tasks (Lambda will not grant course access).
7. **Operations (Planned):** EC2 running Django behind Nginx/Gunicorn, CloudWatch for logs/metrics, IAM instance/execution roles, and AWS Budgets for credit/spend alerts.

---

## 4. Django Apps Structure

- **Implemented:**
  - `accounts`: Custom `User` model (`AbstractUser` subclass), authentication serializers/views, role permissions, JWT token revocation, Django admin configuration, and authentication tests.
  - `courses`: `Course`, `CourseSection`, `Lesson` (video/text/resource), `Enrollment`, `LessonProgress`, `Payment`, and `RazorpayWebhookEvent` models; `services.py` and `payment_services.py`; curriculum/enrollment/learning APIs; Razorpay Test Mode order creation, HMAC-SHA256 verification + captured-payment confirmation, webhook deduplication & lifecycle handling, learner payment history/reconciliation, and admin payment analytics (`/api/payments/*`).
- **Planned (create only when each milestone begins):**
  - `reviews`: Ratings and feedback restricted to enrolled learners.
  - `storage`: S3 upload/download authorization and asset metadata.
  - `skilldna`: Assessments, skill profiles, gap analysis, and rule-based recommendations.
  - `notifications`: In-app and email notifications.

---

## 5. Security & Authorization Guardrails

- A user can update only their own profile.
- Public registration permits only `learner` and `instructor` roles.
- An instructor will manage only courses they own and cannot approve their own course.
- Learners will access protected lessons only with an active enrollment or explicit free-preview permission.
- Payment success will be verified server-side via Razorpay signatures/webhooks, never trusted from browser state.
- Admin endpoints will require explicit server-side admin permissions.
- Never place AWS access keys, `DJANGO_SECRET_KEY`, `DATABASE_URL`, or payment secrets in frontend code or Git.

---

## 6. Signature Feature: Skill DNA Passport (Planned)

A transparent, rule-based first version will derive skill levels from completed learning activities and assessment performance, identify skill gaps, and recommend relevant courses mapped to those skills without requiring external paid AI APIs.
