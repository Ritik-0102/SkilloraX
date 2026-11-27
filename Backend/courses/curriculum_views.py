from django.http import Http404
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Course, CourseSection, Enrollment, Lesson
from .permissions import IsCourseOwner, IsInstructor, IsLessonOwner, IsSectionOwner
from .serializers import (
    CourseSectionPublicSerializer,
    CourseSectionSerializer,
    CourseSectionWriteSerializer,
    LessonReorderSerializer,
    LessonSerializer,
    LessonWriteSerializer,
    PublicCourseSerializer,
    SectionReorderSerializer,
)
from .services import next_lesson_order, next_section_order, reorder_lessons, reorder_sections


class CourseCurriculumView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, course_id):
        course = get_object_or_404(
            Course.objects.select_related("instructor"),
            pk=course_id,
        )
        user = request.user
        is_owner = bool(user and user.is_authenticated and course.instructor_id == user.id)
        is_admin = bool(user and user.is_authenticated and (user.is_staff or user.is_superuser))

        if course.status != Course.Status.PUBLISHED and not (is_owner or is_admin):
            raise Http404("Course not found.")

        enrollment = None
        if user and user.is_authenticated:
            enrollment = Enrollment.objects.filter(learner=user, course=course).first()

        sections = course.sections.prefetch_related("lessons").order_by("order", "id")
        if is_owner or is_admin or enrollment is not None:
            serialized_sections = CourseSectionSerializer(sections, many=True).data
        else:
            serialized_sections = CourseSectionPublicSerializer(sections, many=True).data

        return Response(
            {
                "course": PublicCourseSerializer(course).data,
                "is_enrolled": enrollment is not None,
                "enrollment_id": enrollment.id if enrollment else None,
                "sections": serialized_sections,
            }
        )


class CourseSectionCreateView(APIView):
    permission_classes = [IsAuthenticated, IsInstructor, IsCourseOwner]

    def post(self, request, course_id):
        course = get_object_or_404(Course, pk=course_id)
        self.check_object_permissions(request, course)
        if course.status == Course.Status.PENDING_REVIEW:
            return Response(
                {"detail": "Curriculum cannot be modified while the course is pending review."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = CourseSectionWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        order = serializer.validated_data.get("order") or next_section_order(course)
        section = serializer.save(course=course, order=order)
        return Response(
            {
                "message": "Section created successfully.",
                "section": CourseSectionSerializer(section).data,
            },
            status=status.HTTP_201_CREATED,
        )


class CourseSectionDetailView(APIView):
    permission_classes = [IsAuthenticated, IsInstructor, IsSectionOwner]

    def patch(self, request, section_id):
        section = get_object_or_404(CourseSection.objects.select_related("course"), pk=section_id)
        self.check_object_permissions(request, section)
        if section.course.status == Course.Status.PENDING_REVIEW:
            return Response(
                {"detail": "Curriculum cannot be modified while the course is pending review."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = CourseSectionWriteSerializer(section, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        updated = serializer.save()
        return Response(
            {
                "message": "Section updated successfully.",
                "section": CourseSectionSerializer(updated).data,
            }
        )

    def delete(self, request, section_id):
        section = get_object_or_404(CourseSection.objects.select_related("course"), pk=section_id)
        self.check_object_permissions(request, section)
        if section.course.status == Course.Status.PENDING_REVIEW:
            return Response(
                {"detail": "Curriculum cannot be modified while the course is pending review."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        section.delete()
        return Response({"message": "Section deleted successfully."})


class SectionLessonCreateView(APIView):
    permission_classes = [IsAuthenticated, IsInstructor, IsSectionOwner]

    def post(self, request, section_id):
        section = get_object_or_404(CourseSection.objects.select_related("course"), pk=section_id)
        self.check_object_permissions(request, section)
        if section.course.status == Course.Status.PENDING_REVIEW:
            return Response(
                {"detail": "Curriculum cannot be modified while the course is pending review."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = LessonWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        order = serializer.validated_data.get("order") or next_lesson_order(section)
        lesson = serializer.save(section=section, order=order)
        return Response(
            {
                "message": "Lesson created successfully.",
                "lesson": LessonSerializer(lesson).data,
            },
            status=status.HTTP_201_CREATED,
        )


class LessonDetailView(APIView):
    permission_classes = [IsAuthenticated, IsInstructor, IsLessonOwner]

    def patch(self, request, lesson_id):
        lesson = get_object_or_404(Lesson.objects.select_related("section__course"), pk=lesson_id)
        self.check_object_permissions(request, lesson)
        if lesson.section.course.status == Course.Status.PENDING_REVIEW:
            return Response(
                {"detail": "Curriculum cannot be modified while the course is pending review."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = LessonWriteSerializer(lesson, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        updated = serializer.save()
        return Response(
            {
                "message": "Lesson updated successfully.",
                "lesson": LessonSerializer(updated).data,
            }
        )

    def delete(self, request, lesson_id):
        lesson = get_object_or_404(Lesson.objects.select_related("section__course"), pk=lesson_id)
        self.check_object_permissions(request, lesson)
        if lesson.section.course.status == Course.Status.PENDING_REVIEW:
            return Response(
                {"detail": "Curriculum cannot be modified while the course is pending review."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        lesson.delete()
        return Response({"message": "Lesson deleted successfully."})


class SectionReorderView(APIView):
    permission_classes = [IsAuthenticated, IsInstructor]

    def post(self, request):
        serializer = SectionReorderSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        course = get_object_or_404(Course, pk=serializer.validated_data["course_id"])
        if course.instructor_id != request.user.id:
            return Response(
                {"detail": "You do not have permission to reorder another instructor's sections."},
                status=status.HTTP_403_FORBIDDEN,
            )
        if course.status == Course.Status.PENDING_REVIEW:
            return Response(
                {"detail": "Curriculum cannot be reordered while the course is pending review."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        sections = reorder_sections(course, serializer.validated_data["section_ids"])
        return Response(
            {
                "message": "Sections reordered successfully.",
                "sections": CourseSectionSerializer(sections, many=True).data,
            }
        )


class LessonReorderView(APIView):
    permission_classes = [IsAuthenticated, IsInstructor]

    def post(self, request):
        serializer = LessonReorderSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        section = get_object_or_404(CourseSection.objects.select_related("course"), pk=serializer.validated_data["section_id"])
        if section.course.instructor_id != request.user.id:
            return Response(
                {"detail": "You do not have permission to reorder another instructor's lessons."},
                status=status.HTTP_403_FORBIDDEN,
            )
        if section.course.status == Course.Status.PENDING_REVIEW:
            return Response(
                {"detail": "Curriculum cannot be reordered while the course is pending review."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        lessons = reorder_lessons(section, serializer.validated_data["lesson_ids"])
        return Response(
            {
                "message": "Lessons reordered successfully.",
                "lessons": LessonSerializer(lessons, many=True).data,
            }
        )


class PublicPreviewLessonView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, lesson_id):
        lesson = get_object_or_404(
            Lesson.objects.select_related("section__course"),
            pk=lesson_id,
        )
        course = lesson.section.course
        user = request.user
        is_owner = bool(user and user.is_authenticated and course.instructor_id == user.id)
        is_admin = bool(user and user.is_authenticated and (user.is_staff or user.is_superuser))

        if course.status != Course.Status.PUBLISHED and not (is_owner or is_admin):
            raise Http404("Lesson not found.")

        is_enrolled = bool(
            user
            and user.is_authenticated
            and Enrollment.objects.filter(learner=user, course=course).exists()
        )
        if not (lesson.is_preview or is_enrolled or is_owner or is_admin):
            return Response(
                {"detail": "Enrollment is required to access this lesson."},
                status=status.HTTP_403_FORBIDDEN,
            )

        return Response({"lesson": LessonSerializer(lesson).data})
