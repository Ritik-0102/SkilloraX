# SkilloraX — API Documentation

This document describes the **currently implemented** endpoints in `Backend/` and how `Frontend/js/api.js`, `Frontend/js/auth.js`, and `Frontend/js/guards.js` integrate with them.

- **Local Base URL:** `http://127.0.0.1:8000` (configurable via `window.SKILLORAX_API_BASE_URL` or `<meta name="skillorax-api-base-url">` in the frontend)
- **Database Backing:** PostgreSQL (`skillorax_db` locally via `DB_*` env vars, or `DATABASE_URL` in deployment)
- **Authentication Scheme:** JWT Bearer tokens via `SkilloraXJWTAuthentication` (`Authorization: Bearer <access_token>`)
- **Token Lifetimes & Rotation (`Backend/config/settings.py`):**
  - Access token lifetime: `20 minutes`
  - Refresh token lifetime: `7 days`
  - Refresh rotation: `ROTATE_REFRESH_TOKENS = True`, `BLACKLIST_AFTER_ROTATION = True`
  - Server-side revocation: Each `accounts.User` carries a `token_version` (`tv` JWT claim) checked on every authenticated request and refresh, plus `rest_framework_simplejwt.token_blacklist` for refresh tokens.
- **Default Throttling:**
  - Anonymous (`anon`): `100/hour`
  - Authenticated (`user`): `1000/hour`
- **CORS:** Configured via `CORS_ALLOWED_ORIGINS` (`CORS_ALLOW_CREDENTIALS = True`). Defaults include `http://127.0.0.1:5500`, `http://localhost:5500`, `http://127.0.0.1:3000`, `http://localhost:3000`, and `https://skillora-x.vercel.app`.

---

## Implemented Endpoints

### 1. Health Check
- **URL:** `GET /api/health/`
- **Authentication & Throttling:** None (`AllowAny`, `authentication_classes = []`, `throttle_classes = []`)
- **Behavior:** Executes a lightweight `SELECT 1;` check against the active PostgreSQL database connection without exposing credentials, hostnames, or exception details.
- **Response (`200 OK` when healthy):**
  ```json
  {
    "status": "ok",
    "service": "SkilloraX API",
    "database": "connected"
  }
  ```
- **Response (`503 Service Unavailable` when database is unreachable):**
  ```json
  {
    "status": "degraded",
    "service": "SkilloraX API",
    "database": "unavailable"
  }
  ```

---

### 2. Register Account
- **URL:** `POST /api/auth/register/`
- **Authentication:** None (`AllowAny`, `authentication_classes = []`)
- **Request Body:**
  ```json
  {
    "username": "ritik",
    "email": "ritik@example.com",
    "display_name": "Ritik",
    "role": "learner",
    "password": "StrongPassword!123",
    "password_confirm": "StrongPassword!123"
  }
  ```
  - `role`: `"learner"` (default) or `"instructor"`. Public registration rejects `"admin"` and never sets `is_staff` or `is_superuser`.
  - `email`: Normalized to lowercase and checked case-insensitively for uniqueness.
  - `username`: Trimmed and checked case-insensitively for uniqueness.
  - `password`: Minimum 8 characters; validated with Django's `AUTH_PASSWORD_VALIDATORS` and must match `password_confirm`.
- **Response (`201 Created`):**
  ```json
  {
    "message": "Account created successfully.",
    "user": {
      "id": 1,
      "username": "ritik",
      "email": "ritik@example.com",
      "display_name": "Ritik",
      "role": "learner",
      "is_staff": false,
      "effective_role": "learner",
      "date_joined": "2026-10-11T07:41:32Z"
    },
    "tokens": {
      "access": "<jwt_access_token>",
      "refresh": "<jwt_refresh_token>"
    }
  }
  ```
- **Error (`400 Bad Request`):** Validation errors (e.g., duplicate email/username, password mismatch, weak password, disallowed role).

---

### 3. Login
- **URL:** `POST /api/auth/login/`
- **Authentication:** None (`AllowAny`, `authentication_classes = []`)
- **Request Body:**
  ```json
  {
    "username": "ritik@example.com",
    "password": "StrongPassword!123"
  }
  ```
  - `username` accepts either the user's `username` or case-insensitive `email`.
- **Response (`200 OK`):**
  ```json
  {
    "message": "Login successful.",
    "user": {
      "id": 1,
      "username": "ritik",
      "email": "ritik@example.com",
      "display_name": "Ritik",
      "role": "learner",
      "is_staff": false,
      "effective_role": "learner",
      "date_joined": "2026-10-11T07:41:32Z"
    },
    "tokens": {
      "access": "<jwt_access_token>",
      "refresh": "<jwt_refresh_token>"
    }
  }
  ```
- **Error (`400 Bad Request`):** `"Invalid username or password."` or `"This account is disabled."`

---

### 4. Refresh Access Token
- **URL:** `POST /api/auth/refresh/`
- **Authentication:** None (requires valid, non-blacklisted refresh token with matching `tv`)
- **Handler:** `SkilloraXTokenRefreshView` / `SkilloraXTokenRefreshSerializer`
- **Request Body:**
  ```json
  {
    "refresh": "<jwt_refresh_token>"
  }
  ```
- **Response (`200 OK`):**
  ```json
  {
    "access": "<new_jwt_access_token>",
    "refresh": "<rotated_jwt_refresh_token>"
  }
  ```
- **Error (`401 Unauthorized`):** Returned when the refresh token is expired, blacklisted, rotated, or revoked via logout.

---

### 5. Current Authenticated User
- **URL:** `GET /api/auth/me/`
- **Authentication:** Required (`IsAuthenticated`, header `Authorization: Bearer <access>`)
- **Response (`200 OK`):**
  ```json
  {
    "user": {
      "id": 1,
      "username": "ritik",
      "email": "ritik@example.com",
      "display_name": "Ritik",
      "role": "learner",
      "is_staff": false,
      "effective_role": "learner",
      "date_joined": "2026-10-11T07:41:32Z"
    }
  }
  ```

---

### 6. Logout (Server-Side Token Revocation)
- **URL:** `POST /api/auth/logout/`
- **Authentication:** Required (`IsAuthenticated`, header `Authorization: Bearer <access>`)
- **Request Body (optional):**
  ```json
  {
    "refresh": "<jwt_refresh_token>"
  }
  ```
- **Behavior:**
  - If `refresh` is supplied, validates that it belongs to `request.user` and blacklists it via `token_blacklist`.
  - Increments `request.user.token_version`, immediately invalidating both existing access tokens and outstanding refresh tokens for that user.
- **Response (`200 OK`):**
  ```json
  {
    "message": "Logged out successfully. Session tokens have been revoked.",
    "revoked": true
  }
  ```

---

### 7. Role-Enforced Dashboard Access Checks
Used by `Frontend/js/guards.js` and protected independently on the backend:

- `GET /api/auth/learner/access/` — requires `IsAuthenticated` and `IsLearner` (`role == "learner"` and not staff/superuser).
- `GET /api/auth/instructor/access/` — requires `IsAuthenticated` and `IsInstructor` (`role == "instructor"` and not staff/superuser).
- `GET /api/auth/admin/access/` — requires `IsAuthenticated` and `IsAdminRole` (`is_staff` or `is_superuser`).
- **Response (`200 OK`):**
  ```json
  {
    "authorized": true,
    "dashboard": "instructor",
    "user": { "...": "..." }
  }
  ```
- **Unauthorized:** `401 Unauthorized` when unauthenticated/revoked; `403 Forbidden` when authenticated with a different role.

---

### 8. Django Admin
- **URL:** `/admin/`
- **Access:** Staff/superuser accounts created via `python manage.py createsuperuser`.

---

## Course Management Endpoints (`/api/courses/`)

### 9. List Published Courses & Create Draft Course
- **`GET /api/courses/`** (`AllowAny`)
  - Returns paginated (`page`, `page_size` default `9`, max `50`) **published** courses only (`status == "published"`).
  - Query params:
    - `search` — matches `title`, `short_description`, `description`, `category`, or instructor `username`/`display_name`
    - `category` — case-insensitive exact category filter
    - `difficulty` (or `difficulty_level`) — `beginner`, `intermediate`, or `advanced`
    - `sort` — `newest` (default), `oldest`, `price_asc` (or `price`), `price_desc`
- **`POST /api/courses/`** (`IsAuthenticated`, `IsInstructor`)
  - Creates a new course owned by `request.user` in `"draft"` status (any client-supplied `status` or `instructor` is ignored).
  - Required fields: `title` (min 3), `short_description` (min 10), `description` (min 20), `category`, `difficulty_level`, `price` (`>= 0`), `duration`. Optional: `slug`, `thumbnail_url`, `prerequisites`, `learning_outcomes`.
  - Returns `201 Created`: `{"message": "Course draft created successfully.", "course": {...}}`.

### 10. Instructor Course Listing, Stats & Enrolled Students
- **`GET /api/courses/my-courses/`** (`IsAuthenticated`, `IsInstructor`)
  - Returns paginated courses owned by `request.user`, supporting `search`, `category`, `difficulty`, `status`, and `sort`.
  - Includes `stats`: `{"total", "published", "draft", "pending_review", "rejected", "by_category"}`.
- **`GET /api/courses/instructor/students/`** (`IsAuthenticated`, `IsInstructor`)
  - Returns active and completed enrollments across courses owned by `request.user` (`student_name`, `student_email`, `course_title`, `enrolled_at`, `progress_percentage`, `progress`, `status`, `status_label`). Supports `?search=` and `?course_id=` (always filtered by `course__instructor=request.user`).

### 11. Course Detail, Update, Delete & Submit
- **`GET /api/courses/<id>/`** (`AllowAny` for published courses; owning instructor or admin for non-published; `404` otherwise).
  - Public responses use `PublicCourseSerializer` (excludes `rejection_reason`).
- **`PATCH /api/courses/<id>/`** (`IsAuthenticated`, `IsInstructor`, `IsCourseOwner`)
  - Updates eligible (`draft` or `rejected`) courses; returns `400` if `pending_review` or `published`, and `403` for non-owners or learners.
- **`DELETE /api/courses/<id>/`** (`IsAuthenticated`, `IsInstructor`, `IsCourseOwner`)
  - Deletes eligible (`draft` or `rejected`) courses; returns `400` if `pending_review` or `published`.
- **`POST /api/courses/<id>/submit/`** (`IsAuthenticated`, `IsInstructor`, `IsCourseOwner`)
  - Transitions a `draft` or `rejected` course to `pending_review` and clears any previous `rejection_reason`.

### 12. Admin Course Moderation
All admin course endpoints require `IsAuthenticated` and `IsAdminRole` (`is_staff` or `is_superuser`); learners and instructors receive `403 Forbidden`.
- **`GET /api/courses/admin/all/`** — Paginated list of all courses with `stats` (`total`, `published`, `draft`, `pending_review`, `rejected`, `by_category`) and filters (`search`, `category`, `difficulty`, `status`, `sort`).
- **`POST /api/courses/admin/<id>/approve/`** — Approves a `pending_review` course, sets `status="published"`, sets `published_at`, and clears `rejection_reason`.
- **`POST /api/courses/admin/<id>/reject/`** — Requires `{"rejection_reason": "..."}` (min 5 chars); transitions a `pending_review` course to `rejected`.
- **`POST /api/courses/admin/<id>/unpublish/`** — Transitions a `published` course back to `draft` and clears `published_at`.

---

## Curriculum Endpoints (`/api/courses/`)

- **`GET /api/courses/<course_id>/curriculum/`** (`AllowAny` for published courses; owning instructor or admin for non-published; `404` otherwise)
  - Returns `course`, `is_enrolled`, `enrollment_id`, and ordered `sections` with nested `lessons`.
  - Unenrolled visitors only see `video_url`/`content`/`resource_url` for lessons with `is_preview = true`; non-preview lessons conceal protected content/URLs.
- **`GET /api/courses/lessons/<lesson_id>/preview/`** (`AllowAny`)
  - Returns full lesson details when `is_preview = true` (or if authenticated user is enrolled, the owning instructor, or admin); returns `403 Forbidden` for non-preview lessons otherwise.
- **`POST /api/courses/<course_id>/sections/`** (`IsAuthenticated`, `IsInstructor`, `IsCourseOwner`) — Creates a section (`title`, optional `description`, `order`). Locked while course is `pending_review`.
- **`PATCH / DELETE /api/courses/sections/<section_id>/`** (`IsAuthenticated`, `IsInstructor`, `IsSectionOwner`) — Updates or deletes a section.
- **`POST /api/courses/sections/reorder/`** (`IsAuthenticated`, `IsInstructor`) — Body: `{"course_id": <id>, "section_ids": [...]}`. Validates ownership and exact section ID set.
- **`POST /api/courses/sections/<section_id>/lessons/`** (`IsAuthenticated`, `IsInstructor`, `IsSectionOwner`) — Creates a `video`, `text`, or `resource` lesson with type-specific validation.
- **`PATCH / DELETE /api/courses/lessons/<lesson_id>/`** (`IsAuthenticated`, `IsInstructor`, `IsLessonOwner`) — Updates or deletes a lesson.
- **`POST /api/courses/lessons/reorder/`** (`IsAuthenticated`, `IsInstructor`) — Body: `{"section_id": <id>, "lesson_ids": [...]}`. Validates ownership and exact lesson ID set.

---

## Enrollment & Learning Progress Endpoints (`/api/enrollments/`)

All `/api/enrollments/` endpoints require `IsAuthenticated` and `IsLearner` (and `IsEnrollmentOwner` on object routes).

- **`POST /api/enrollments/`**
  - Body: `{"course_id": <id>}`
  - Enforces published-only, no duplicates (`400`), and blocks unpaid direct enrollment on paid courses (`price > 0` returns `402 Payment Required` with `{"detail": "...", "payment_required": true}`).
  - Free published courses (`price == 0`) return `201 Created` with the `enrollment` record.
- **`GET /api/enrollments/my-learning/`** — Returns `summary` (`total_enrollments`, `active_count`, `completed_count`) and enrolled courses with recalculated `progress` (`total_lessons`, `completed_lessons`, `completed_lesson_ids`, `progress_percentage`, `is_completed`, `completed_at`, `last_accessed_lesson_id`). Optional `?status=active|completed`.
- **`GET /api/enrollments/<enrollment_id>/`** — Returns single enrollment details for the owning learner.
- **`GET /api/enrollments/<enrollment_id>/curriculum/`** — Returns enrollment state, backend-calculated `progress`, and full ordered sections/lessons with per-lesson `is_completed`.
- **`GET /api/enrollments/<enrollment_id>/lessons/<lesson_id>/`** — Verifies lesson belongs to the enrolled course, updates `last_accessed_lesson`, and returns full lesson data + `is_completed` + `progress`.
- **`POST /api/enrollments/<enrollment_id>/lessons/<lesson_id>/complete/`** — Body: `{"is_completed": true}` (optional, defaults `true`). Updates `LessonProgress`, recalculates `progress_percentage = round((completed / total) * 100)` server-side (handling 0-lesson courses safely), and marks enrollment `completed` with `completed_at` when all lessons are complete.
- **`GET /api/enrollments/<enrollment_id>/progress/`** — Returns current enrollment status and backend-calculated `progress`.

---

## Frontend Session & Token Handling

- `Frontend/js/api.js` (`SkilloraXAPI`): Central base URL configuration, JSON `fetch` wrapper, `Authorization: Bearer` header injection, automatic single-flight 401 refresh retry, and DRF error extraction. Exposes `courses`, `enrollments`, and `payments` clients. Configurable via `useCookieAuth: true` for future production HttpOnly cookies.
- `Frontend/js/auth.js` (`SkilloraXAuth`): Never stores passwords in browser storage; stores local dev session tokens in tab-scoped `sessionStorage` (avoiding `localStorage` for refresh tokens) and clears all session state on logout or failed refresh.
- `Frontend/js/guards.js` (`SkilloraXGuards`): Calls `/api/auth/learner/access/`, `/api/auth/instructor/access/`, and `/api/auth/admin/access/` to enforce role-based access and redirect unauthorized users.

---

## Razorpay Payment Endpoints (`/api/payments/`)

Requires Razorpay Test Mode environment variables (`RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`, `RAZORPAY_CURRENCY=INR`, `RAZORPAY_ENABLED=True`). `RAZORPAY_KEY_SECRET` and `RAZORPAY_WEBHOOK_SECRET` are strictly server-side and never sent to the frontend.

- **`POST /api/payments/create-order/`** (`IsAuthenticated`, `IsLearner`)
  - Request body: `{"course_id": <id>}` (any client-supplied amount/price is ignored).
  - Validates published course, paid price (`price > 0`), and no existing enrollment; converts PostgreSQL `Course.price` to paise with `Decimal` arithmetic; creates Razorpay order via official SDK; saves local `Payment(status="created")` with price snapshot.
  - Returns `201 Created`: `{"payment_id", "razorpay_order_id", "razorpay_key_id", "amount", "amount_inr", "currency", "course": {"id", "title"}}`.
  - Returns `503` if Razorpay credentials are missing/disabled or `502` on gateway network error (leaving no misleading `Payment` record).
- **`POST /api/payments/verify/`** (`IsAuthenticated`, `IsLearner`)
  - Request body: `{"razorpay_order_id", "razorpay_payment_id", "razorpay_signature"}`.
  - Verifies payment ownership, validates HMAC-SHA256 signature against the server-stored `razorpay_order_id` and `RAZORPAY_KEY_SECRET`, fetches payment from Razorpay SDK, verifies `order_id`, `amount`, and `currency` against the stored `Payment` record, and requires `status == "captured"` before calling `create_verified_enrollment` inside a locked database transaction (`select_for_update`).
  - Idempotent: repeated verification returns `200 OK` without creating duplicate enrollments. Rejects uncaptured (`authorized`/`failed`), wrong-user (`403`), unknown (`404`), or tampered (`400`) verifications.
- **`POST /api/payments/webhook/`** (`AllowAny`, `csrf_exempt`)
  - Preserves raw `request.body` and validates `X-Razorpay-Signature` with `RAZORPAY_WEBHOOK_SECRET` before parsing JSON.
  - Deduplicates via `RazorpayWebhookEvent.event_id` (`X-Razorpay-Event-Id` header or payload `id`), stores sanitized payload (`card` sub-object stripped), handles `payment.authorized`, `payment.captured`, `payment.failed`, and `order.paid`, prevents downgrading already `captured`/`refunded` payments from out-of-order events, and grants enrollment strictly on confirmed capture.
- **`GET /api/payments/my-payments/`** (`IsAuthenticated`, `IsLearner`)
  - Returns only the authenticated learner's payment history with `display_status` (`Processing`, `Successful`, `Failed`, `Refunded`), `transaction_reference`, `payment_date`, and `enrollment_id`.
- **`POST /api/payments/<payment_id>/reconcile/`** (`IsAuthenticated`, `IsLearner`)
  - Queries Razorpay `order.payments` for uncertain (`created`/`authorized`) orders belonging to the learner and safely unlocks enrollment if captured on the gateway.
- **`GET /api/payments/instructor/earnings/`** (`IsAuthenticated`, `IsInstructor`)
  - Returns `summary` (`this_month`, `all_time`, `pending_payout`, `paid_out`, `payouts_implemented`, `payout_status_note`, `currency`) and `course_breakdown` (`course_id`, `title`, `price`, `successful_enrollments`, `captured_payments`, `estimated_revenue`) computed strictly from captured `Payment.amount` snapshots on courses owned by `request.user`.
- **`GET /api/payments/admin/overview/`** (`IsAuthenticated`, `IsAdminRole`)
  - Returns backend-aggregated `summary` (`total_successful_transactions`, `total_failed_transactions`, `total_processing_transactions`, `total_captured_revenue` from `captured` payments only), `course_breakdown`, and `recent_transactions`.

---

## Planned Endpoints (Not Yet Implemented)

Future milestones will introduce API endpoints for:
- Email verification and password reset (`accounts`)
- Presigned S3 uploads and authorized media downloads (`storage`)
- Wishlist and cart persistence (`courses`)
- Reviews, assessments, Skill DNA recommendations, and certificates (`reviews`, `skilldna`)
