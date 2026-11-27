from django.contrib import admin
from .models import (
    Course,
    CourseSection,
    Enrollment,
    Lesson,
    LessonProgress,
    Payment,
    RazorpayWebhookEvent,
)


@admin.register(Course)
class CourseAdmin(admin.ModelAdmin):
    list_display = ("title", "instructor", "category", "difficulty_level", "price", "status", "created_at")
    list_filter = ("status", "difficulty_level", "category")
    search_fields = ("title", "short_description", "instructor__username", "instructor__email")
    prepopulated_fields = {"slug": ("title",)}
    readonly_fields = ("created_at", "updated_at", "published_at")


@admin.register(CourseSection)
class CourseSectionAdmin(admin.ModelAdmin):
    list_display = ("title", "course", "order", "created_at")
    list_filter = ("course",)
    search_fields = ("title", "course__title")


@admin.register(Lesson)
class LessonAdmin(admin.ModelAdmin):
    list_display = ("title", "section", "lesson_type", "duration_minutes", "order", "is_preview")
    list_filter = ("lesson_type", "is_preview")
    search_fields = ("title", "section__title", "section__course__title")


@admin.register(Enrollment)
class EnrollmentAdmin(admin.ModelAdmin):
    list_display = ("learner", "course", "status", "enrolled_at", "completed_at")
    list_filter = ("status",)
    search_fields = ("learner__username", "learner__email", "course__title")


@admin.register(LessonProgress)
class LessonProgressAdmin(admin.ModelAdmin):
    list_display = ("enrollment", "lesson", "is_completed", "completed_at", "updated_at")
    list_filter = ("is_completed",)


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "learner",
        "course",
        "amount",
        "currency",
        "status",
        "razorpay_order_id",
        "razorpay_payment_id",
        "paid_at",
    )
    list_filter = ("status", "currency")
    search_fields = ("razorpay_order_id", "razorpay_payment_id", "receipt", "learner__username", "course__title")
    readonly_fields = ("created_at", "updated_at", "paid_at")


@admin.register(RazorpayWebhookEvent)
class RazorpayWebhookEventAdmin(admin.ModelAdmin):
    list_display = ("event_id", "event_type", "processing_status", "received_at", "processed_at")
    list_filter = ("processing_status", "event_type")
    search_fields = ("event_id", "event_type")
    readonly_fields = ("received_at", "processed_at")
