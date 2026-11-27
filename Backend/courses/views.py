from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Course, Enrollment
from .pagination import CoursePagination
from .permissions import IsAdminRole, IsCourseOwner, IsInstructor
from .serializers import (
    AdminRejectCourseSerializer,
    CourseSerializer,
    CourseWriteSerializer,
    InstructorStudentSerializer,
    PublicCourseSerializer,
)


def apply_course_filters(queryset, params, include_status=False, public_sort=False):
    """Apply search, category, difficulty, status, and sorting query parameters."""
    search = (params.get("search") or "").strip()
    if search:
        queryset = queryset.filter(
            Q(title__icontains=search)
            | Q(short_description__icontains=search)
            | Q(description__icontains=search)
            | Q(category__icontains=search)
            | Q(instructor__username__icontains=search)
            | Q(instructor__display_name__icontains=search)
        )

    category = (params.get("category") or "").strip()
    if category and category.lower() != "all":
        queryset = queryset.filter(category__iexact=category)

    difficulty = (params.get("difficulty") or params.get("difficulty_level") or "").strip()
    if difficulty and difficulty.lower() != "all":
        queryset = queryset.filter(difficulty_level__iexact=difficulty)

    if include_status:
        course_status = (params.get("status") or "").strip()
        if course_status and course_status.lower() != "all":
            queryset = queryset.filter(status__iexact=course_status)

    sort_key = (params.get("sort") or "newest").strip().lower()
    if sort_key == "oldest":
        return queryset.order_by("published_at", "created_at", "id") if public_sort else queryset.order_by("created_at", "id")
    if sort_key in {"price_asc", "price"}:
        return queryset.order_by("price", "-created_at", "-id")
    if sort_key in {"price_desc", "-price"}:
        return queryset.order_by("-price", "-created_at", "-id")
    # Default: newest
    if public_sort:
        return queryset.order_by("-published_at", "-created_at", "-id")
    return queryset.order_by("-created_at", "-id")


def compute_course_stats(queryset):
    """Aggregate course counts by status and category for dashboards."""
    agg = queryset.aggregate(
        total=Count("id"),
        published=Count("id", filter=Q(status=Course.Status.PUBLISHED)),
        draft=Count("id", filter=Q(status=Course.Status.DRAFT)),
        pending_review=Count("id", filter=Q(status=Course.Status.PENDING_REVIEW)),
        rejected=Count("id", filter=Q(status=Course.Status.REJECTED)),
    )
    cat_rows = queryset.values("category").annotate(count=Count("id")).order_by("-count", "category")
    agg["by_category"] = [
        {"category": row["category"], "count": row["count"]} for row in cat_rows
    ]
    return agg


class CourseListCreateView(APIView):
    def get_permissions(self):
        if self.request.method == "POST":
            return [IsAuthenticated(), IsInstructor()]
        return [AllowAny()]

    def get(self, request):
        qs = Course.objects.select_related("instructor").filter(status=Course.Status.PUBLISHED)
        qs = apply_course_filters(qs, request.query_params, include_status=False, public_sort=True)
        paginator = CoursePagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        serializer = PublicCourseSerializer(page, many=True)
        return paginator.get_paginated_response(serializer.data)

    def post(self, request):
        serializer = CourseWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        course = serializer.save(instructor=request.user, status=Course.Status.DRAFT)
        return Response(
            {
                "message": "Course draft created successfully.",
                "course": CourseSerializer(course).data,
            },
            status=status.HTTP_201_CREATED,
        )


class InstructorCourseListView(APIView):
    permission_classes = [IsAuthenticated, IsInstructor]

    def get(self, request):
        base_qs = Course.objects.select_related("instructor").filter(instructor=request.user)
        stats = compute_course_stats(base_qs)
        qs = apply_course_filters(base_qs, request.query_params, include_status=True, public_sort=False)
        paginator = CoursePagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        serializer = CourseSerializer(page, many=True)
        return paginator.get_paginated_response_with_stats(serializer.data, stats)


class CourseDetailView(APIView):
    def get_permissions(self):
        if self.request.method in ("PATCH", "DELETE"):
            return [IsAuthenticated(), IsInstructor(), IsCourseOwner()]
        return [AllowAny()]

    def _get_course(self, pk):
        return get_object_or_404(Course.objects.select_related("instructor"), pk=pk)

    def get(self, request, pk):
        course = self._get_course(pk)
        if course.status == Course.Status.PUBLISHED:
            return Response({"course": PublicCourseSerializer(course).data})

        user = request.user
        is_owner = bool(user and user.is_authenticated and course.instructor_id == user.id)
        is_admin = bool(user and user.is_authenticated and (user.is_staff or user.is_superuser))
        if not (is_owner or is_admin):
            # Never expose draft, pending, or rejected courses publicly
            raise Http404("Course not found.")
        return Response({"course": CourseSerializer(course).data})

    def patch(self, request, pk):
        course = self._get_course(pk)
        self.check_object_permissions(request, course)
        if not course.is_editable_by_instructor():
            return Response(
                {
                    "detail": (
                        f"Courses in '{course.get_status_display()}' status cannot be edited directly. "
                        "Only Draft or Rejected courses can be edited."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        serializer = CourseWriteSerializer(course, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        updated = serializer.save()
        return Response(
            {
                "message": "Course updated successfully.",
                "course": CourseSerializer(updated).data,
            }
        )

    def delete(self, request, pk):
        course = self._get_course(pk)
        self.check_object_permissions(request, course)
        if not course.is_deletable_by_instructor():
            return Response(
                {
                    "detail": (
                        f"Courses in '{course.get_status_display()}' status cannot be deleted. "
                        "Only Draft or Rejected courses can be deleted."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        course.delete()
        return Response({"message": "Course deleted successfully."}, status=status.HTTP_200_OK)


class InstructorSubmitCourseView(APIView):
    permission_classes = [IsAuthenticated, IsInstructor, IsCourseOwner]

    def post(self, request, pk):
        course = get_object_or_404(Course.objects.select_related("instructor"), pk=pk)
        self.check_object_permissions(request, course)
        if course.status not in {Course.Status.DRAFT, Course.Status.REJECTED}:
            return Response(
                {"detail": f"Cannot submit a course in '{course.get_status_display()}' status."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        course.status = Course.Status.PENDING_REVIEW
        course.rejection_reason = ""
        course.published_at = None
        course.save(update_fields=["status", "rejection_reason", "published_at", "updated_at"])
        return Response(
            {
                "message": "Course submitted for admin review.",
                "course": CourseSerializer(course).data,
            }
        )


class AdminCourseListView(APIView):
    permission_classes = [IsAuthenticated, IsAdminRole]

    def get(self, request):
        base_qs = Course.objects.select_related("instructor").all()
        stats = compute_course_stats(base_qs)
        qs = apply_course_filters(base_qs, request.query_params, include_status=True, public_sort=False)
        paginator = CoursePagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        serializer = CourseSerializer(page, many=True)
        return paginator.get_paginated_response_with_stats(serializer.data, stats)


class AdminApproveCourseView(APIView):
    permission_classes = [IsAuthenticated, IsAdminRole]

    def post(self, request, pk):
        course = get_object_or_404(Course.objects.select_related("instructor"), pk=pk)
        if course.status != Course.Status.PENDING_REVIEW:
            return Response(
                {"detail": "Only courses pending review can be approved and published."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        course.status = Course.Status.PUBLISHED
        course.rejection_reason = ""
        course.published_at = timezone.now()
        course.save(update_fields=["status", "rejection_reason", "published_at", "updated_at"])
        return Response(
            {
                "message": "Course approved and published.",
                "course": CourseSerializer(course).data,
            }
        )


class AdminRejectCourseView(APIView):
    permission_classes = [IsAuthenticated, IsAdminRole]

    def post(self, request, pk):
        course = get_object_or_404(Course.objects.select_related("instructor"), pk=pk)
        if course.status != Course.Status.PENDING_REVIEW:
            return Response(
                {"detail": "Only courses pending review can be rejected."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        serializer = AdminRejectCourseSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        course.status = Course.Status.REJECTED
        course.rejection_reason = serializer.validated_data["rejection_reason"]
        course.published_at = None
        course.save(update_fields=["status", "rejection_reason", "published_at", "updated_at"])
        return Response(
            {
                "message": "Course rejected.",
                "course": CourseSerializer(course).data,
            }
        )


class AdminUnpublishCourseView(APIView):
    permission_classes = [IsAuthenticated, IsAdminRole]

    def post(self, request, pk):
        course = get_object_or_404(Course.objects.select_related("instructor"), pk=pk)
        if course.status != Course.Status.PUBLISHED:
            return Response(
                {"detail": "Only published courses can be unpublished."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        course.status = Course.Status.DRAFT
        course.published_at = None
        course.save(update_fields=["status", "published_at", "updated_at"])
        return Response(
            {
                "message": "Course unpublished and returned to draft.",
                "course": CourseSerializer(course).data,
            }
        )


class InstructorStudentsListView(APIView):
    permission_classes = [IsAuthenticated, IsInstructor]

    def get(self, request):
        qs = (
            Enrollment.objects.select_related("learner", "course")
            .filter(
                course__instructor=request.user,
                status__in=[Enrollment.Status.ACTIVE, Enrollment.Status.COMPLETED],
            )
            .order_by("-enrolled_at", "-id")
        )

        course_id = (request.query_params.get("course_id") or "").strip()
        if course_id.isdigit():
            qs = qs.filter(course_id=int(course_id))

        search = (request.query_params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(learner__username__icontains=search)
                | Q(learner__display_name__icontains=search)
                | Q(learner__email__icontains=search)
                | Q(course__title__icontains=search)
            )

        data = InstructorStudentSerializer(qs, many=True).data
        return Response(
            {
                "count": len(data),
                "results": data,
            }
        )
