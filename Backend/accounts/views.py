from django.db import DatabaseError, connection
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenRefreshView

from .permissions import IsAdminRole, IsInstructor, IsLearner
from .serializers import (
    LoginSerializer,
    LogoutSerializer,
    RegisterSerializer,
    SkilloraXTokenRefreshSerializer,
    UserSerializer,
)


def issue_tokens_for_user(user):
    """Build JWT refresh and access tokens stamped with role and token_version."""
    refresh = RefreshToken.for_user(user)
    refresh["role"] = user.role
    refresh["username"] = user.username
    refresh["tv"] = user.token_version
    return {"access": str(refresh.access_token), "refresh": str(refresh)}


class HealthView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = []

    def get(self, request):
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1;")
                cursor.fetchone()
        except (DatabaseError, Exception):
            return Response(
                {
                    "status": "degraded",
                    "service": "SkilloraX API",
                    "database": "unavailable",
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        return Response(
            {
                "status": "ok",
                "service": "SkilloraX API",
                "database": "connected",
            },
            status=status.HTTP_200_OK,
        )


class RegisterView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(
            {
                "message": "Account created successfully.",
                "user": UserSerializer(user).data,
                "tokens": issue_tokens_for_user(user),
            },
            status=status.HTTP_201_CREATED,
        )


class LoginView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        serializer = LoginSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data["user"]
        return Response(
            {
                "message": "Login successful.",
                "user": UserSerializer(user).data,
                "tokens": issue_tokens_for_user(user),
            }
        )


class SkilloraXTokenRefreshView(TokenRefreshView):
    serializer_class = SkilloraXTokenRefreshSerializer


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response({"user": UserSerializer(request.user).data})


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = LogoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        raw_refresh = (serializer.validated_data.get("refresh") or "").strip()

        if raw_refresh:
            try:
                token = RefreshToken(raw_refresh)
                if str(token.get("user_id")) != str(request.user.id):
                    return Response(
                        {"detail": "Refresh token does not belong to the authenticated user."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                token.blacklist()
            except TokenError:
                # Ignore already-blacklisted/expired tokens; token_version bump still revokes session.
                pass

        request.user.token_version += 1
        request.user.save(update_fields=["token_version"])

        return Response(
            {
                "message": "Logged out successfully. Session tokens have been revoked.",
                "revoked": True,
            }
        )


class LearnerDashboardAccessView(APIView):
    permission_classes = [IsAuthenticated, IsLearner]

    def get(self, request):
        return Response(
            {
                "authorized": True,
                "dashboard": "learner",
                "user": UserSerializer(request.user).data,
            }
        )


class InstructorDashboardAccessView(APIView):
    permission_classes = [IsAuthenticated, IsInstructor]

    def get(self, request):
        return Response(
            {
                "authorized": True,
                "dashboard": "instructor",
                "user": UserSerializer(request.user).data,
            }
        )


class AdminDashboardAccessView(APIView):
    permission_classes = [IsAuthenticated, IsAdminRole]

    def get(self, request):
        return Response(
            {
                "authorized": True,
                "dashboard": "admin",
                "user": UserSerializer(request.user).data,
            }
        )
