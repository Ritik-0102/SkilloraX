from rest_framework.permissions import BasePermission
from accounts.permissions import IsAdminRole, IsInstructor, IsLearner


class IsCourseOwner(BasePermission):
    """Object-level permission allowing only the owning instructor."""

    message = "You do not have permission to modify another instructor's course."

    def has_object_permission(self, request, view, obj):
        return bool(request.user and request.user.is_authenticated and obj.instructor_id == request.user.id)


class IsSectionOwner(BasePermission):
    """Object-level permission allowing only the instructor who owns the parent course."""

    message = "You do not have permission to modify another instructor's section."

    def has_object_permission(self, request, view, obj):
        return bool(request.user and request.user.is_authenticated and obj.course.instructor_id == request.user.id)


class IsLessonOwner(BasePermission):
    """Object-level permission allowing only the instructor who owns the parent course."""

    message = "You do not have permission to modify another instructor's lesson."

    def has_object_permission(self, request, view, obj):
        return bool(
            request.user
            and request.user.is_authenticated
            and obj.section.course.instructor_id == request.user.id
        )


class IsEnrollmentOwner(BasePermission):
    """Object-level permission allowing only the enrolled learner."""

    message = "You do not have permission to access another learner's enrollment."

    def has_object_permission(self, request, view, obj):
        return bool(request.user and request.user.is_authenticated and obj.learner_id == request.user.id)


__all__ = [
    "IsAdminRole",
    "IsInstructor",
    "IsLearner",
    "IsCourseOwner",
    "IsSectionOwner",
    "IsLessonOwner",
    "IsEnrollmentOwner",
]
