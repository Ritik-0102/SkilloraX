from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Course, Enrollment, Lesson, LessonProgress
from .permissions import IsEnrollmentOwner, IsLearner
from .serializers import (
    CourseSectionSerializer,
    EnrollmentCreateSerializer,
    EnrollmentSerializer,
    LessonCompleteSerializer,
    LessonSerializer,
    PublicCourseSerializer,
)
from .services import (
    PaymentRequiredError,
    calculate_enrollment_progress,
    enroll_learner_in_course,
    mark_lesson_completed,
)


class EnrollmentCreateView(APIView):
    permission_classes = [IsAuthenticated, IsLearner]

    def post(self, request):
        serializer = EnrollmentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        course = get_object_or_404(
            Course.objects.select_related("instructor"),
            pk=serializer.validated_data["course_id"],
        )
        try:
            enrollment = enroll_learner_in_course(request.user, course)
        except PaymentRequiredError as exc:
            return Response(
                {
                    "detail": str(exc),
                    "payment_required": True,
                    "price": str(course.price),
                },
                status=status.HTTP_402_PAYMENT_REQUIRED,
            )

        return Response(
            {
                "message": "Enrolled successfully! You can now start learning.",
                "enrollment": EnrollmentSerializer(enrollment).data,
            },
            status=status.HTTP_201_CREATED,
        )


class MyLearningListView(APIView):
    permission_classes = [IsAuthenticated, IsLearner]

    def get(self, request):
        enrollments = (
            Enrollment.objects.select_related("course", "course__instructor")
            .filter(learner=request.user)
            .order_by("-enrolled_at")
        )
        status_filter = (request.query_params.get("status") or "").strip().lower()
        if status_filter in {Enrollment.Status.ACTIVE, Enrollment.Status.COMPLETED}:
            enrollments = enrollments.filter(status=status_filter)

        all_qs = Enrollment.objects.filter(learner=request.user)
        return Response(
            {
                "summary": {
                    "total_enrollments": all_qs.count(),
                    "active_count": all_qs.filter(status=Enrollment.Status.ACTIVE).count(),
                    "completed_count": all_qs.filter(status=Enrollment.Status.COMPLETED).count(),
                },
                "results": EnrollmentSerializer(enrollments, many=True).data,
            }
        )


class EnrollmentDetailView(APIView):
    permission_classes = [IsAuthenticated, IsLearner, IsEnrollmentOwner]

    def get(self, request, enrollment_id):
        enrollment = get_object_or_404(
            Enrollment.objects.select_related("course", "course__instructor"),
            pk=enrollment_id,
        )
        self.check_object_permissions(request, enrollment)
        return Response({"enrollment": EnrollmentSerializer(enrollment).data})


class EnrollmentCurriculumView(APIView):
    permission_classes = [IsAuthenticated, IsLearner, IsEnrollmentOwner]

    def get(self, request, enrollment_id):
        enrollment = get_object_or_404(
            Enrollment.objects.select_related("course", "course__instructor"),
            pk=enrollment_id,
        )
        self.check_object_permissions(request, enrollment)

        progress = calculate_enrollment_progress(enrollment)
        completed_set = set(progress["completed_lesson_ids"])
        sections = enrollment.course.sections.prefetch_related("lessons").order_by("order", "id")
        sections_data = CourseSectionSerializer(sections, many=True).data
        for sec in sections_data:
            for les in sec.get("lessons", []):
                les["is_completed"] = les["id"] in completed_set

        return Response(
            {
                "enrollment": {
                    "id": enrollment.id,
                    "status": enrollment.status,
                    "enrolled_at": enrollment.enrolled_at,
                    "completed_at": enrollment.completed_at,
                    "last_accessed_lesson": enrollment.last_accessed_lesson_id,
                },
                "course": PublicCourseSerializer(enrollment.course).data,
                "progress": progress,
                "sections": sections_data,
            }
        )


class EnrollmentLessonDetailView(APIView):
    permission_classes = [IsAuthenticated, IsLearner, IsEnrollmentOwner]

    def get(self, request, enrollment_id, lesson_id):
        enrollment = get_object_or_404(
            Enrollment.objects.select_related("course"),
            pk=enrollment_id,
        )
        self.check_object_permissions(request, enrollment)

        lesson = get_object_or_404(
            Lesson.objects.select_related("section"),
            pk=lesson_id,
            section__course_id=enrollment.course_id,
        )
        enrollment.last_accessed_lesson = lesson
        enrollment.save(update_fields=["last_accessed_lesson"])

        is_completed = LessonProgress.objects.filter(
            enrollment=enrollment,
            lesson=lesson,
            is_completed=True,
        ).exists()

        return Response(
            {
                "lesson": LessonSerializer(lesson).data,
                "is_completed": is_completed,
                "progress": calculate_enrollment_progress(enrollment),
            }
        )


class EnrollmentLessonCompleteView(APIView):
    permission_classes = [IsAuthenticated, IsLearner, IsEnrollmentOwner]

    def post(self, request, enrollment_id, lesson_id):
        enrollment = get_object_or_404(
            Enrollment.objects.select_related("course"),
            pk=enrollment_id,
        )
        self.check_object_permissions(request, enrollment)

        lesson = get_object_or_404(
            Lesson.objects.select_related("section"),
            pk=lesson_id,
            section__course_id=enrollment.course_id,
        )
        serializer = LessonCompleteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        completed = serializer.validated_data.get("is_completed", True)

        progress_record, summary = mark_lesson_completed(enrollment, lesson, completed=completed)
        return Response(
            {
                "message": "Lesson marked as complete." if progress_record.is_completed else "Lesson marked as incomplete.",
                "lesson_id": lesson.id,
                "is_completed": progress_record.is_completed,
                "enrollment_status": enrollment.status,
                "progress": summary,
            }
        )


class EnrollmentProgressView(APIView):
    permission_classes = [IsAuthenticated, IsLearner, IsEnrollmentOwner]

    def get(self, request, enrollment_id):
        enrollment = get_object_or_404(
            Enrollment.objects.select_related("course"),
            pk=enrollment_id,
        )
        self.check_object_permissions(request, enrollment)
        return Response(
            {
                "enrollment_id": enrollment.id,
                "status": enrollment.status,
                "progress": calculate_enrollment_progress(enrollment),
            }
        )
