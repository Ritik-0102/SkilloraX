from rest_framework.permissions import BasePermission
from .models import User


class IsLearner(BasePermission):
    """Allow access only to active non-admin users with the learner role."""

    message = "Learner account privileges are required."

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and user.is_active
            and not (user.is_staff or user.is_superuser)
            and user.role == User.Role.LEARNER
        )


class IsInstructor(BasePermission):
    """Allow access only to active non-admin users with the instructor role."""

    message = "Instructor account privileges are required."

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and user.is_active
            and not (user.is_staff or user.is_superuser)
            and user.role == User.Role.INSTRUCTOR
        )


class IsAdminRole(BasePermission):
    """Allow access only to active staff or superuser administrator accounts."""

    message = "Administrator privileges are required."

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and user.is_active
            and (user.is_staff or user.is_superuser)
        )
