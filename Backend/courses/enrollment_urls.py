from django.urls import path
from .learning_views import (
    EnrollmentCreateView,
    EnrollmentCurriculumView,
    EnrollmentDetailView,
    EnrollmentLessonCompleteView,
    EnrollmentLessonDetailView,
    EnrollmentProgressView,
    MyLearningListView,
)

urlpatterns = [
    path("", EnrollmentCreateView.as_view(), name="enrollment_create"),
    path("my-learning/", MyLearningListView.as_view(), name="my_learning"),
    path("<int:enrollment_id>/", EnrollmentDetailView.as_view(), name="enrollment_detail"),
    path("<int:enrollment_id>/curriculum/", EnrollmentCurriculumView.as_view(), name="enrollment_curriculum"),
    path(
        "<int:enrollment_id>/lessons/<int:lesson_id>/",
        EnrollmentLessonDetailView.as_view(),
        name="enrollment_lesson_detail",
    ),
    path(
        "<int:enrollment_id>/lessons/<int:lesson_id>/complete/",
        EnrollmentLessonCompleteView.as_view(),
        name="enrollment_lesson_complete",
    ),
    path("<int:enrollment_id>/progress/", EnrollmentProgressView.as_view(), name="enrollment_progress"),
]
