from decimal import Decimal
from django.db import transaction
from django.db.models import Max
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .models import Course, CourseSection, Enrollment, Lesson, LessonProgress


class PaymentRequiredError(Exception):
    """Raised when attempting unpaid direct enrollment in a paid course."""


def next_section_order(course):
    max_order = course.sections.aggregate(m=Max("order"))["m"]
    return (max_order or 0) + 1


def next_lesson_order(section):
    max_order = section.lessons.aggregate(m=Max("order"))["m"]
    return (max_order or 0) + 1


@transaction.atomic
def reorder_sections(course, ordered_ids):
    existing_ids = list(course.sections.values_list("id", flat=True))
    if not ordered_ids or len(ordered_ids) != len(existing_ids) or set(ordered_ids) != set(existing_ids):
        raise ValidationError(
            {"section_ids": "Provide the exact list of all section IDs belonging to this course."}
        )
    sections_by_id = {s.id: s for s in course.sections.all()}
    to_update = []
    for idx, section_id in enumerate(ordered_ids, start=1):
        sec = sections_by_id[section_id]
        sec.order = idx
        to_update.append(sec)
    CourseSection.objects.bulk_update(to_update, ["order"])
    return course.sections.order_by("order", "id")


@transaction.atomic
def reorder_lessons(section, ordered_ids):
    existing_ids = list(section.lessons.values_list("id", flat=True))
    if not ordered_ids or len(ordered_ids) != len(existing_ids) or set(ordered_ids) != set(existing_ids):
        raise ValidationError(
            {"lesson_ids": "Provide the exact list of all lesson IDs belonging to this section."}
        )
    lessons_by_id = {lesson.id: lesson for lesson in section.lessons.all()}
    to_update = []
    for idx, lesson_id in enumerate(ordered_ids, start=1):
        lesson = lessons_by_id[lesson_id]
        lesson.order = idx
        to_update.append(lesson)
    Lesson.objects.bulk_update(to_update, ["order"])
    return section.lessons.order_by("order", "id")


def enroll_learner_in_course(learner, course):
    if course.status != Course.Status.PUBLISHED:
        raise ValidationError({"course": "Only published courses can be enrolled in."})

    if Enrollment.objects.filter(learner=learner, course=course).exists():
        raise ValidationError({"course": "You are already enrolled in this course."})

    if course.price > Decimal("0.00"):
        raise PaymentRequiredError(
            "Payment integration is enabled via Razorpay checkout. Paid courses require verified payment before enrollment."
        )

    return Enrollment.objects.create(learner=learner, course=course)


@transaction.atomic
def create_verified_enrollment(learner, course):
    """Create or fetch an enrollment strictly after server-side verified payment capture."""
    enrollment, created = Enrollment.objects.get_or_create(
        learner=learner,
        course=course,
    )
    return enrollment, created


def calculate_enrollment_progress(enrollment):
    total_lessons = Lesson.objects.filter(section__course_id=enrollment.course_id).count()
    completed_ids = list(
        LessonProgress.objects.filter(
            enrollment=enrollment,
            is_completed=True,
            lesson__section__course_id=enrollment.course_id,
        ).values_list("lesson_id", flat=True)
    )
    completed_count = len(completed_ids)
    percentage = round((completed_count / total_lessons) * 100) if total_lessons > 0 else 0

    return {
        "total_lessons": total_lessons,
        "completed_lessons": completed_count,
        "completed_lesson_ids": completed_ids,
        "progress_percentage": percentage,
        "is_completed": enrollment.status == Enrollment.Status.COMPLETED,
        "completed_at": enrollment.completed_at,
        "last_accessed_lesson_id": enrollment.last_accessed_lesson_id,
    }


@transaction.atomic
def mark_lesson_completed(enrollment, lesson, completed=True):
    if lesson.section.course_id != enrollment.course_id:
        raise ValidationError({"lesson": "Lesson does not belong to the enrolled course."})

    now = timezone.now()
    progress, _ = LessonProgress.objects.get_or_create(
        enrollment=enrollment,
        lesson=lesson,
        defaults={
            "is_completed": completed,
            "completed_at": now if completed else None,
        },
    )
    if progress.is_completed != completed:
        progress.is_completed = completed
        progress.completed_at = now if completed else None
        progress.save(update_fields=["is_completed", "completed_at", "updated_at"])

    enrollment.last_accessed_lesson = lesson
    total_lessons = Lesson.objects.filter(section__course_id=enrollment.course_id).count()
    completed_count = LessonProgress.objects.filter(
        enrollment=enrollment,
        is_completed=True,
        lesson__section__course_id=enrollment.course_id,
    ).count()

    if total_lessons > 0 and completed_count >= total_lessons:
        enrollment.status = Enrollment.Status.COMPLETED
        if not enrollment.completed_at:
            enrollment.completed_at = now
    else:
        enrollment.status = Enrollment.Status.ACTIVE
        enrollment.completed_at = None

    enrollment.save(update_fields=["status", "completed_at", "last_accessed_lesson"])
    return progress, calculate_enrollment_progress(enrollment)
