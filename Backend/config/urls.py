from django.contrib import admin
from django.urls import include, path
from accounts.views import (
    AdminDashboardAccessView,
    HealthView,
    InstructorDashboardAccessView,
    LearnerDashboardAccessView,
    LoginView,
    LogoutView,
    MeView,
    RegisterView,
    SkilloraXTokenRefreshView,
)

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/health/", HealthView.as_view(), name="health"),
    path("api/auth/register/", RegisterView.as_view(), name="register"),
    path("api/auth/login/", LoginView.as_view(), name="login"),
    path("api/auth/refresh/", SkilloraXTokenRefreshView.as_view(), name="token_refresh"),
    path("api/auth/me/", MeView.as_view(), name="me"),
    path("api/auth/logout/", LogoutView.as_view(), name="logout"),
    path("api/auth/learner/access/", LearnerDashboardAccessView.as_view(), name="learner_access"),
    path("api/auth/instructor/access/", InstructorDashboardAccessView.as_view(), name="instructor_access"),
    path("api/auth/admin/access/", AdminDashboardAccessView.as_view(), name="admin_access"),
    path("api/courses/", include("courses.urls")),
    path("api/enrollments/", include("courses.enrollment_urls")),
    path("api/payments/", include("courses.payment_urls")),
]
