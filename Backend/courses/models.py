from decimal import Decimal
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinLengthValidator, MinValueValidator
from django.db import models
from django.utils.text import slugify


class Course(models.Model):
    class DifficultyLevel(models.TextChoices):
        BEGINNER = "beginner", "Beginner"
        INTERMEDIATE = "intermediate", "Intermediate"
        ADVANCED = "advanced", "Advanced"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PENDING_REVIEW = "pending_review", "Pending Review"
        PUBLISHED = "published", "Published"
        REJECTED = "rejected", "Rejected"

    VALID_TRANSITIONS = {
        Status.DRAFT: {Status.DRAFT, Status.PENDING_REVIEW},
        Status.PENDING_REVIEW: {Status.PENDING_REVIEW, Status.PUBLISHED, Status.REJECTED},
        Status.PUBLISHED: {Status.PUBLISHED, Status.DRAFT},
        Status.REJECTED: {Status.REJECTED, Status.PENDING_REVIEW},
    }

    title = models.CharField(max_length=200, validators=[MinLengthValidator(3)])
    slug = models.SlugField(max_length=220, unique=True)
    short_description = models.CharField(max_length=300, validators=[MinLengthValidator(10)])
    description = models.TextField(validators=[MinLengthValidator(20)])
    instructor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="courses",
    )
    category = models.CharField(max_length=80, db_index=True)
    difficulty_level = models.CharField(
        max_length=20,
        choices=DifficultyLevel.choices,
        default=DifficultyLevel.BEGINNER,
        db_index=True,
    )
    price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    thumbnail_url = models.URLField(max_length=500, blank=True)
    duration = models.CharField(max_length=60)
    prerequisites = models.TextField(blank=True)
    learning_outcomes = models.TextField(blank=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
        db_index=True,
    )
    rejection_reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status", "created_at"], name="courses_status_created_idx"),
            models.Index(fields=["status", "category"], name="courses_status_cat_idx"),
            models.Index(fields=["status", "difficulty_level"], name="courses_status_diff_idx"),
            models.Index(fields=["instructor", "status"], name="courses_instr_status_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(price__gte=0),
                name="courses_price_gte_0",
            ),
        ]

    def __str__(self):
        return f"{self.title} ({self.get_status_display()})"

    def can_transition_to(self, new_status):
        allowed = self.VALID_TRANSITIONS.get(self.status, set())
        return new_status in allowed

    def is_deletable_by_instructor(self):
        return self.status in {self.Status.DRAFT, self.Status.REJECTED}

    def is_editable_by_instructor(self):
        return self.status in {self.Status.DRAFT, self.Status.REJECTED}

    def clean(self):
        super().clean()
        if self.pk:
            previous_status = (
                Course.objects.filter(pk=self.pk).values_list("status", flat=True).first()
            )
            if previous_status and self.status not in self.VALID_TRANSITIONS.get(previous_status, set()):
                raise ValidationError(
                    {"status": f"Invalid status transition from '{previous_status}' to '{self.status}'."}
                )
        if self.status == self.Status.REJECTED and not (self.rejection_reason or "").strip():
            raise ValidationError({"rejection_reason": "A rejection reason is required when rejecting a course."})

    def _generate_unique_slug(self):
        base_slug = slugify(self.title)[:200] or "course"
        candidate = base_slug
        counter = 2
        qs = Course.objects.all()
        if self.pk:
            qs = qs.exclude(pk=self.pk)
        while qs.filter(slug=candidate).exists():
            suffix = f"-{counter}"
            candidate = f"{base_slug[: 220 - len(suffix)]}{suffix}"
            counter += 1
        return candidate

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = self._generate_unique_slug()
        super().save(*args, **kwargs)


class CourseSection(models.Model):
    course = models.ForeignKey(
        Course,
        on_delete=models.CASCADE,
        related_name="sections",
    )
    title = models.CharField(max_length=200, validators=[MinLengthValidator(2)])
    description = models.TextField(blank=True)
    order = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["order", "id"]
        indexes = [
            models.Index(fields=["course", "order"], name="courses_sec_course_order_idx"),
        ]

    def __str__(self):
        return f"{self.course.title} — {self.order}. {self.title}"


class Lesson(models.Model):
    class LessonType(models.TextChoices):
        VIDEO = "video", "Video"
        TEXT = "text", "Text"
        RESOURCE = "resource", "Resource"

    section = models.ForeignKey(
        CourseSection,
        on_delete=models.CASCADE,
        related_name="lessons",
    )
    title = models.CharField(max_length=200, validators=[MinLengthValidator(2)])
    description = models.TextField(blank=True)
    lesson_type = models.CharField(
        max_length=20,
        choices=LessonType.choices,
        default=LessonType.VIDEO,
        db_index=True,
    )
    content = models.TextField(blank=True)
    video_url = models.URLField(max_length=500, blank=True)
    resource_url = models.URLField(max_length=500, blank=True)
    duration_minutes = models.PositiveIntegerField(default=0)
    order = models.PositiveIntegerField(default=1)
    is_preview = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["order", "id"]
        indexes = [
            models.Index(fields=["section", "order"], name="courses_les_sec_order_idx"),
            models.Index(fields=["section", "is_preview"], name="courses_les_sec_prev_idx"),
        ]

    def __str__(self):
        return f"{self.section.title} — {self.order}. {self.title}"

    def clean(self):
        super().clean()
        if self.lesson_type == self.LessonType.VIDEO and not (self.video_url or "").strip():
            raise ValidationError({"video_url": "A video URL is required for video lessons."})
        if self.lesson_type == self.LessonType.TEXT and not (self.content or "").strip():
            raise ValidationError({"content": "Text content is required for text lessons."})
        if self.lesson_type == self.LessonType.RESOURCE and not (self.resource_url or "").strip():
            raise ValidationError({"resource_url": "A resource URL is required for resource lessons."})


class Enrollment(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        COMPLETED = "completed", "Completed"

    learner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="enrollments",
    )
    course = models.ForeignKey(
        Course,
        on_delete=models.CASCADE,
        related_name="enrollments",
    )
    enrolled_at = models.DateTimeField(auto_now_add=True, db_index=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
        db_index=True,
    )
    completed_at = models.DateTimeField(null=True, blank=True)
    last_accessed_lesson = models.ForeignKey(
        Lesson,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )

    class Meta:
        ordering = ["-enrolled_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["learner", "course"],
                name="unique_learner_course_enrollment",
            ),
        ]
        indexes = [
            models.Index(fields=["learner", "status"], name="courses_enr_learner_st_idx"),
            models.Index(fields=["course", "status"], name="courses_enr_course_st_idx"),
        ]

    def __str__(self):
        return f"{self.learner.username} -> {self.course.title} ({self.status})"


class LessonProgress(models.Model):
    enrollment = models.ForeignKey(
        Enrollment,
        on_delete=models.CASCADE,
        related_name="lesson_progress",
    )
    lesson = models.ForeignKey(
        Lesson,
        on_delete=models.CASCADE,
        related_name="progress_records",
    )
    is_completed = models.BooleanField(default=False, db_index=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["lesson__section__order", "lesson__order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["enrollment", "lesson"],
                name="unique_enrollment_lesson_progress",
            ),
        ]
        indexes = [
            models.Index(fields=["enrollment", "is_completed"], name="courses_prog_enr_comp_idx"),
        ]

    def __str__(self):
        state = "done" if self.is_completed else "pending"
        return f"{self.enrollment_id}:{self.lesson_id} ({state})"

    def clean(self):
        super().clean()
        if self.enrollment_id and self.lesson_id:
            if self.lesson.section.course_id != self.enrollment.course_id:
                raise ValidationError(
                    {"lesson": "Lesson does not belong to the enrolled course."}
                )


class Payment(models.Model):
    class Status(models.TextChoices):
        CREATED = "created", "Created"
        AUTHORIZED = "authorized", "Authorized"
        CAPTURED = "captured", "Captured"
        FAILED = "failed", "Failed"
        REFUNDED = "refunded", "Refunded"

    learner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="payments",
    )
    course = models.ForeignKey(
        Course,
        on_delete=models.CASCADE,
        related_name="payments",
    )
    enrollment = models.ForeignKey(
        Enrollment,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="payments",
    )
    razorpay_order_id = models.CharField(max_length=100, unique=True)
    razorpay_payment_id = models.CharField(max_length=100, null=True, blank=True, unique=True)
    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    currency = models.CharField(max_length=10, default="INR")
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.CREATED,
        db_index=True,
    )
    receipt = models.CharField(max_length=64, blank=True)
    failure_reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(amount__gt=0),
                name="courses_payment_amount_gt_0",
            ),
            models.UniqueConstraint(
                fields=["learner", "course"],
                condition=models.Q(status="captured"),
                name="unique_captured_payment_per_learner_course",
            ),
        ]
        indexes = [
            models.Index(fields=["learner", "created_at"], name="courses_pay_lrn_crt_idx"),
            models.Index(fields=["learner", "status"], name="courses_pay_lrn_st_idx"),
            models.Index(fields=["course", "status"], name="courses_pay_crs_st_idx"),
            models.Index(fields=["status", "paid_at"], name="courses_pay_st_paid_idx"),
        ]

    @property
    def amount_paise(self):
        return int((self.amount * Decimal("100")).quantize(Decimal("1")))

    def __str__(self):
        return f"Payment {self.razorpay_order_id} ({self.status}) - {self.course.title}"


class RazorpayWebhookEvent(models.Model):
    class ProcessingStatus(models.TextChoices):
        RECEIVED = "received", "Received"
        PROCESSED = "processed", "Processed"
        IGNORED = "ignored", "Ignored"
        FAILED = "failed", "Failed"

    event_id = models.CharField(max_length=120, unique=True)
    event_type = models.CharField(max_length=80, db_index=True)
    payload = models.JSONField()
    received_at = models.DateTimeField(auto_now_add=True, db_index=True)
    processed_at = models.DateTimeField(null=True, blank=True)
    processing_status = models.CharField(
        max_length=20,
        choices=ProcessingStatus.choices,
        default=ProcessingStatus.RECEIVED,
        db_index=True,
    )
    processing_error = models.TextField(blank=True)

    class Meta:
        ordering = ["-received_at"]
        indexes = [
            models.Index(fields=["event_type", "processing_status"], name="courses_wh_type_st_idx"),
        ]

    def __str__(self):
        return f"Webhook {self.event_id} ({self.event_type}: {self.processing_status})"
