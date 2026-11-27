# SkilloraX — Project Roadmap

## Milestone 1 — Repository Consolidation and Architecture Baseline (Completed)
- Consolidated everything into the main `SkilloraX/` repository and removed duplicate nested copies.
- Preserved existing Vercel-compatible `Frontend/` pages (`index.html`, `educator.html`, `admin.html`, `logo.jpeg`), theme, branding, and layouts.
- Preserved existing `Backend/` Django 5.2 authentication foundation, local `.env`, `.venv/`, and `db.sqlite3`.
- Added root `.gitignore`, `README.md`, and `Documentation/` aligned with actual implementation.

**Acceptance:** Single clean `SkilloraX/` project directory; original Git history/remote intact; no secrets or runtime artifacts tracked; Django checks/tests and frontend assets verified.

---

## Milestone 2 — Authentication Integration (Implemented — Core Auth & Guards)
- Created `Frontend/js/api.js`, `Frontend/js/auth.js`, and `Frontend/js/guards.js`.
- Connected `Frontend/index.html` registration (`username`, `display_name`, `email`, `role`, `password`, `password_confirm`) and login (`username` or `email` + `password`) to `/api/auth/register/` and `/api/auth/login/`.
- Added server-side JWT revocation (`token_blacklist` + `token_version` on `accounts.User`), automatic refresh handling (`/api/auth/refresh/`), and role-enforced dashboard access endpoints (`/api/auth/learner/access/`, `/api/auth/instructor/access/`, `/api/auth/admin/access/`).
- Protected `Frontend/educator.html` and `Frontend/admin.html` with backend-verified role guards and real logout.
- **Remaining in future auth hardening:** Email verification, password reset flow, and instructor approval workflow.

**Acceptance:** Learner, instructor, and admin authentication, role isolation, token refresh, and post-logout revocation verified via automated tests.

---

## Milestone 3 — PostgreSQL Database Integration (Completed — Database Foundation)
- Configured PostgreSQL (`psycopg` 3.x) as the primary database via `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` (and `DATABASE_URL` / `DB_SSLMODE` for cloud portability), keeping SQLite strictly as an explicit `USE_SQLITE=True` fallback.
- Applied all Django, `accounts`, and `token_blacklist` migrations to PostgreSQL (`skillorax_db`).
- Migrated existing SQLite users (including superuser, learner, and instructor accounts with original IDs, PBKDF2 password hashes, roles, and `token_version`) and blacklist records into PostgreSQL and reset sequences.
- Verified Django checks and all `accounts` authentication tests on PostgreSQL.

## Milestone 4 — Course Management System (Completed)
- Created `courses` Django app with `Course` model (`Draft`, `Pending Review`, `Published`, `Rejected`), unique slug generation, composite indexes, and price constraints in PostgreSQL (`skillorax_db`).
- Implemented server-side ownership & role permissions (`IsInstructor`, `IsCourseOwner`, `IsAdminRole`), search, category/difficulty filtering, sorting, and pagination.
- Connected `Frontend/educator.html` (create, edit, submit, delete, rejection feedback, stats), `Frontend/admin.html` (all courses, approve, reject with reason, unpublish, category/status stats), and `Frontend/index.html` (public published listings, search, category/difficulty filters, sort, pagination, course detail modal).
- Verified via model, permission, API, and end-to-end approval workflow tests.

**Acceptance:** Instructors create and submit courses, administrators approve/reject/unpublish, and learners browse only published PostgreSQL-backed courses.

---

## Milestone 5 — Course Curriculum & Learning System (Completed)
- Added `CourseSection`, `Lesson` (`video`, `text`, `resource`), `Enrollment`, and `LessonProgress` models and applied `courses.0002` migration to PostgreSQL (`skillorax_db`).
- Implemented instructor curriculum CRUD + reordering APIs (`/api/courses/<id>/curriculum/`, sections, lessons, reorder) and Curriculum Editor in `Frontend/educator.html`.
- Implemented free-course enrollment, paid-course `402` gate, preview lesson protection, `Frontend/my-learning.html`, and `Frontend/learning.html` course player with safe video/text/resource rendering and server-calculated progress tracking.

**Acceptance:** Full flow verified end-to-end (course -> sections -> lessons -> publish -> enroll -> access -> complete -> progress & completion).

---

## Milestone 6 — Razorpay Payment Integration (Completed — Test Mode Ready)
- Added `razorpay` Python SDK and environment-only Test Mode configuration (`RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`, `RAZORPAY_CURRENCY=INR`, `RAZORPAY_ENABLED`).
- Added `Payment` and `RazorpayWebhookEvent` models (`courses.0003` migration) in PostgreSQL (`skillorax_db`) with immutable order price snapshots, partial unique capture constraints, and webhook deduplication.
- Implemented `/api/payments/create-order/`, `/api/payments/verify/`, `/api/payments/webhook/`, `/api/payments/my-payments/`, `/api/payments/<id>/reconcile/`, and `/api/payments/admin/overview/`.
- Integrated Razorpay Standard Checkout into `Frontend/index.html`, learner Payment History & safe status refresh into `Frontend/my-learning.html`, and backend-aggregated Payment Overview into `Frontend/admin.html`.
- Verified via mocked Razorpay SDK unit/API/webhook/security tests (`courses.tests_payments`).

**Acceptance:** Paid enrollment activates only after server-side signature verification and confirmed captured payment; webhook replays and out-of-order events are handled idempotently.

---

## Milestone 7 — Render Backend Deployment Preparation (Prepared — Pending User Deployment)
- Configured production settings in `Backend/config/settings.py` (`DJANGO_DEBUG=False` support, strict `DJANGO_SECRET_KEY` check in production, `DJANGO_ALLOWED_HOSTS` + `RENDER_EXTERNAL_HOSTNAME`, `CSRF_TRUSTED_ORIGINS`, reverse-proxy HTTPS headers, WhiteNoise static files, and stdout logging).
- Upgraded `GET /api/health/` to verify live database connectivity (`200` `database: "connected"` / `503` `database: "unavailable"`).
- Added Gunicorn & WhiteNoise to `Backend/requirements.txt`, created `Backend/build.sh`, `Backend/.python-version`, and root `render.yaml`, and prepared configurable production API URL resolution in `Frontend/js/api.js`.
- Added [Render Deployment](Render-Deployment.md) documentation while keeping architecture portable to AWS EC2 / S3 / CloudFront / IAM / CloudWatch.

---

## Milestone 8 — AWS Foundation & Media Storage (Next)
- Confirm Free Plan service/region (`ap-south-1`) eligibility and project permissions.
- Configure AWS Budgets alerts and least-privilege IAM roles.
- Create private S3 bucket with lifecycle/retention controls.
- Implement presigned upload and backend-authorized download URLs for course media.

**Acceptance:** Instructor upload works without exposing AWS keys; unauthorized users cannot access protected course content.

---

## Milestone 8 — Skill DNA Passport and Certificates
- Add assessments and attempt records.
- Map outcomes to skills and compute transparent rule-based skill levels.
- Recommend next courses based on skill gaps and issue verifiable completion certificates.

**Acceptance:** Recommendations are explainable from recorded learner activity and assessment rules.

---

## Milestone 9 — Admin, Notifications, and Quality
- Connect `Frontend/admin.html` to moderation, user/instructor management, order/refund inspection, and platform analytics APIs.
- Add notifications, expanded automated tests, rate limiting, structured logging, error handling, and accessibility/responsive checks.

---

## Milestone 10 — Production Deployment
- Deploy Django on eligible EC2 capacity using Nginx/Gunicorn over HTTPS.
- Configure PostgreSQL, static assets, S3, CloudFront, Lambda, and CloudWatch.
- Configure Vercel frontend production API base URL, Django `CORS_ALLOWED_ORIGINS`, and `DJANGO_ALLOWED_HOSTS`.
- Test end-to-end registration, purchase, enrollment, media access, and role isolation.
- Establish backup/export procedures prior to AWS Free Plan expiration.

---

## Definition of Done
A feature is complete only when its UI, API, database behavior, permissions, error states, and automated tests work together end-to-end.
