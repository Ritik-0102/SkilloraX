# SkilloraX — Database Schema

## 1. Current Database Configuration

- **Primary Engine:** PostgreSQL (`django.db.backends.postgresql` via `psycopg` 3.x), configured in `Backend/config/settings.py`.
- **Environment-Based Credentials:**
  - Local / standard PostgreSQL variables: `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST` (default `localhost`), `DB_PORT` (default `5432`), plus optional `DB_SSLMODE` and `DB_CONN_MAX_AGE` (default `600`).
  - Cloud / connection-string alternative: `DATABASE_URL` parsed via `dj-database-url`.
  - Explicit local SQLite fallback: set `USE_SQLITE=True` to use `Backend/db.sqlite3` without PostgreSQL.
- **Auth User Model:** `AUTH_USER_MODEL = "accounts.User"`

---

## 2. Implemented Schema (Current)

### `accounts.User` (table: `accounts_user`)

Defined in `Backend/accounts/models.py` and created by `Backend/accounts/migrations/0001_initial.py` + `0002_user_token_version.py`. Extends `django.contrib.auth.models.AbstractUser`.

| Column | Type | Constraints / Options | Notes |
| --- | --- | --- | --- |
| `id` | `BigAutoField` (`bigint` identity) | Primary Key | Auto-increment (`DEFAULT_AUTO_FIELD`) |
| `username` | `CharField(150)` | Unique, Not Null | Inherited from `AbstractUser` |
| `password` | `CharField(128)` | Not Null | Inherited from `AbstractUser` (PBKDF2 hashed) |
| `email` | `EmailField(254)` | Unique, Not Null | Overridden to enforce uniqueness; included in `REQUIRED_FIELDS` |
| `role` | `CharField(20)` | Choices: `learner`, `instructor`; Default: `learner` | Public signup allows only these two roles |
| `display_name` | `CharField(120)` | Blank allowed | Optional display name |
| `token_version` | `PositiveIntegerField` | Default: `1`, Not Null | Incremented on logout to revoke active JWT sessions server-side |
| `first_name` | `CharField(150)` | Blank allowed | Inherited from `AbstractUser` |
| `last_name` | `CharField(150)` | Blank allowed | Inherited from `AbstractUser` |
| `is_staff` | `BooleanField` | Default: `False` | Controls Django Admin & admin endpoint access |
| `is_active` | `BooleanField` | Default: `True` | Soft-disable account flag |
| `is_superuser` | `BooleanField` | Default: `False` | Inherited from `PermissionsMixin` |
| `date_joined` | `DateTimeField` | Default: `timezone.now` | Account creation timestamp |
| `last_login` | `DateTimeField` | Nullable | Last login timestamp |

### `courses.Course` (table: `courses_course`)

Defined in `Backend/courses/models.py` and created by `Backend/courses/migrations/0001_initial.py`.

| Column | Type | Constraints / Options | Notes |
| --- | --- | --- | --- |
| `id` | `BigAutoField` (`bigint` identity) | Primary Key | Auto-increment |
| `title` | `CharField(200)` | Not Null, `MinLengthValidator(3)` | Course title |
| `slug` | `SlugField(220)` | Unique, Not Null, Indexed | Auto-generated uniquely from `title` when omitted |
| `short_description` | `CharField(300)` | Not Null, `MinLengthValidator(10)` | Summary displayed on cards |
| `description` | `TextField` | Not Null, `MinLengthValidator(20)` | Full course syllabus/description |
| `instructor_id` | `ForeignKey` (`accounts_user.id`) | `ON DELETE CASCADE`, Indexed | Owning instructor (`accounts.User`) |
| `category` | `CharField(80)` | Not Null, Indexed | Course category |
| `difficulty_level` | `CharField(20)` | Choices: `beginner`, `intermediate`, `advanced`; Default: `beginner`; Indexed | Difficulty tier |
| `price` | `DecimalField(10, 2)` | `price >= 0` (`CheckConstraint`: `courses_price_gte_0`) | Price in INR (`0.00` allowed for free) |
| `thumbnail_url` | `URLField(500)` | Blank allowed | Optional cover image URL |
| `duration` | `CharField(60)` | Not Null | e.g., `42h` |
| `prerequisites` | `TextField` | Blank allowed | Optional prerequisites |
| `learning_outcomes` | `TextField` | Blank allowed | Optional learning outcomes |
| `status` | `CharField(20)` | Choices: `draft`, `pending_review`, `published`, `rejected`; Default: `draft`; Indexed | Moderation workflow status |
| `rejection_reason` | `TextField` | Blank allowed | Required when rejected by admin |
| `created_at` | `DateTimeField` | `auto_now_add=True`, Indexed | Creation timestamp |
| `updated_at` | `DateTimeField` | `auto_now=True` | Last update timestamp |
| `published_at` | `DateTimeField` | Nullable | Timestamp when approved/published |

- **Composite Indexes on `courses_course`:**
  - `(status, created_at)` (`courses_status_created_idx`)
  - `(status, category)` (`courses_status_cat_idx`)
  - `(status, difficulty_level)` (`courses_status_diff_idx`)
  - `(instructor_id, status)` (`courses_instr_status_idx`)

### `courses.CourseSection` (table: `courses_coursesection`)

| Column | Type | Constraints / Options | Notes |
| --- | --- | --- | --- |
| `id` | `BigAutoField` | Primary Key | Auto-increment |
| `course_id` | `ForeignKey` (`courses_course.id`) | `ON DELETE CASCADE` | Parent course |
| `title` | `CharField(200)` | Not Null, `MinLengthValidator(2)` | Section title |
| `description` | `TextField` | Blank allowed | Section summary |
| `order` | `PositiveIntegerField` | Default: `1` | Display order (`courses_sec_course_order_idx`) |
| `created_at` / `updated_at` | `DateTimeField` | Auto timestamps | Audit timestamps |

### `courses.Lesson` (table: `courses_lesson`)

| Column | Type | Constraints / Options | Notes |
| --- | --- | --- | --- |
| `id` | `BigAutoField` | Primary Key | Auto-increment |
| `section_id` | `ForeignKey` (`courses_coursesection.id`) | `ON DELETE CASCADE` | Parent section |
| `title` | `CharField(200)` | Not Null, `MinLengthValidator(2)` | Lesson title |
| `description` | `TextField` | Blank allowed | Lesson description |
| `lesson_type` | `CharField(20)` | Choices: `video`, `text`, `resource`; Default: `video`; Indexed | Determines required content/URL field |
| `content` | `TextField` | Blank allowed | Required for `text` lessons |
| `video_url` | `URLField(500)` | Blank allowed | Required for `video` lessons |
| `resource_url` | `URLField(500)` | Blank allowed | Required for `resource` lessons |
| `duration_minutes` | `PositiveIntegerField` | Default: `0` | Lesson length in minutes |
| `order` | `PositiveIntegerField` | Default: `1` | Order within section (`courses_les_sec_order_idx`) |
| `is_preview` | `BooleanField` | Default: `False`, Indexed | Free preview flag (`courses_les_sec_prev_idx`) |
| `created_at` / `updated_at` | `DateTimeField` | Auto timestamps | Audit timestamps |

### `courses.Enrollment` (table: `courses_enrollment`)

| Column | Type | Constraints / Options | Notes |
| --- | --- | --- | --- |
| `id` | `BigAutoField` | Primary Key | Auto-increment |
| `learner_id` | `ForeignKey` (`accounts_user.id`) | `ON DELETE CASCADE` | Enrolled learner |
| `course_id` | `ForeignKey` (`courses_course.id`) | `ON DELETE CASCADE` | Enrolled course |
| `enrolled_at` | `DateTimeField` | `auto_now_add=True`, Indexed | Enrollment timestamp |
| `status` | `CharField(20)` | Choices: `active`, `completed`; Default: `active`; Indexed | Completion state |
| `completed_at` | `DateTimeField` | Nullable | Set when 100% of lessons are completed |
| `last_accessed_lesson_id` | `ForeignKey` (`courses_lesson.id`) | `ON DELETE SET NULL`, Nullable | Tracks resume position |

- **Unique Constraint:** `(learner_id, course_id)` (`unique_learner_course_enrollment`)
- **Indexes:** `(learner_id, status)` (`courses_enr_learner_st_idx`), `(course_id, status)` (`courses_enr_course_st_idx`)

### `courses.LessonProgress` (table: `courses_lessonprogress`)

| Column | Type | Constraints / Options | Notes |
| --- | --- | --- | --- |
| `id` | `BigAutoField` | Primary Key | Auto-increment |
| `enrollment_id` | `ForeignKey` (`courses_enrollment.id`) | `ON DELETE CASCADE` | Parent enrollment |
| `lesson_id` | `ForeignKey` (`courses_lesson.id`) | `ON DELETE CASCADE` | Completed/tracked lesson |
| `is_completed` | `BooleanField` | Default: `False`, Indexed | Completion status |
| `completed_at` | `DateTimeField` | Nullable | Completion timestamp |
| `updated_at` | `DateTimeField` | `auto_now=True` | Last update timestamp |

- **Unique Constraint:** `(enrollment_id, lesson_id)` (`unique_enrollment_lesson_progress`)
- **Index:** `(enrollment_id, is_completed)` (`courses_prog_enr_comp_idx`)

### `courses.Payment` (table: `courses_payment`)

| Column | Type | Constraints / Options | Notes |
| --- | --- | --- | --- |
| `id` | `BigAutoField` | Primary Key | Auto-increment |
| `learner_id` | `ForeignKey` (`accounts_user.id`) | `ON DELETE CASCADE` | Purchasing learner |
| `course_id` | `ForeignKey` (`courses_course.id`) | `ON DELETE CASCADE` | Target paid course |
| `enrollment_id` | `ForeignKey` (`courses_enrollment.id`) | `ON DELETE SET NULL`, Nullable | Set strictly after captured verification |
| `razorpay_order_id` | `CharField(100)` | Unique, Not Null | Gateway order identifier |
| `razorpay_payment_id` | `CharField(100)` | Unique, Nullable | Gateway payment reference |
| `amount` | `DecimalField(10, 2)` | `amount > 0` (`CheckConstraint`: `courses_payment_amount_gt_0`) | Immutable order price snapshot in INR |
| `currency` | `CharField(10)` | Default: `"INR"` | Order currency |
| `status` | `CharField(20)` | Choices: `created`, `authorized`, `captured`, `failed`, `refunded`; Default: `created`; Indexed | Payment lifecycle state |
| `receipt` | `CharField(64)` | Blank allowed | Order receipt ID (`<= 40` chars sent to Razorpay) |
| `failure_reason` | `TextField` | Blank allowed | Gateway failure description if failed |
| `created_at` | `DateTimeField` | `auto_now_add=True`, Indexed | Creation timestamp |
| `updated_at` | `DateTimeField` | `auto_now=True` | Last update timestamp |
| `paid_at` | `DateTimeField` | Nullable | Capture timestamp |

- **Partial Unique Constraint:** `(learner_id, course_id)` where `status = 'captured'` (`unique_captured_payment_per_learner_course`)
- **Indexes:** `(learner_id, created_at)` (`courses_pay_lrn_crt_idx`), `(learner_id, status)` (`courses_pay_lrn_st_idx`), `(course_id, status)` (`courses_pay_crs_st_idx`), `(status, paid_at)` (`courses_pay_st_paid_idx`)

### `courses.RazorpayWebhookEvent` (table: `courses_razorpaywebhookevent`)

| Column | Type | Constraints / Options | Notes |
| --- | --- | --- | --- |
| `id` | `BigAutoField` | Primary Key | Auto-increment |
| `event_id` | `CharField(120)` | Unique, Not Null | Razorpay event deduplication ID (`X-Razorpay-Event-Id` or fallback) |
| `event_type` | `CharField(80)` | Not Null, Indexed | e.g., `payment.authorized`, `payment.captured`, `payment.failed`, `order.paid` |
| `payload` | `JSONField` | Not Null | Sanitized webhook payload (excludes sensitive raw card sub-objects) |
| `received_at` | `DateTimeField` | `auto_now_add=True`, Indexed | Arrival timestamp |
| `processed_at` | `DateTimeField` | Nullable | Completion/failure timestamp |
| `processing_status` | `CharField(20)` | Choices: `received`, `processed`, `ignored`, `failed`; Default: `received`; Indexed | Idempotent processing state |
| `processing_error` | `TextField` | Blank allowed | Recorded failure details for debugging |

- **Index:** `(event_type, processing_status)` (`courses_wh_type_st_idx`)

### Token Blacklist Tables (`rest_framework_simplejwt.token_blacklist`)
- `token_blacklist_outstandingtoken` — tracks issued refresh tokens (`jti`, `token`, `created_at`, `expires_at`, `user_id`).
- `token_blacklist_blacklistedtoken` — tracks rotated and logged-out refresh tokens (`blacklisted_at`, `token_id`).

Standard Django framework tables (`auth_group`, `auth_permission`, `django_content_type`, `django_admin_log`, `django_session`, `django_migrations`) are also created by `python manage.py migrate`.

---

## 3. Planned Entities (Not Yet Implemented)

The following entities are part of the target domain architecture and will be modeled with proper migrations in upcoming milestones:

- **Accounts & Profiles:** `InstructorProfile` (approval status, bio, payout metadata)
- **Assets & Categories:** `Category`, `CourseAsset`
- **Shopping & Cart:** `WishlistItem`, `CartItem`
- **Feedback:** `Review`
- **Skill DNA & Credentials:** `Assessment`, `AssessmentAttempt`, `SkillProfile`, `Certificate`
- **Communications:** `Notification`
