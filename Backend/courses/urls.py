from django.urls import path
from .curriculum_views import (
    CourseCurriculumView,
    CourseSectionCreateView,
    CourseSectionDetailView,
    LessonDetailView,
    LessonReorderView,
    PublicPreviewLessonView,
    SectionLessonCreateView,
    SectionReorderView,
)
from .views import (
    AdminApproveCourseView,
    AdminCourseListView,
    AdminRejectCourseView,
    AdminUnpublishCourseView,
    CourseDetailView,
    CourseListCreateView,
    InstructorCourseListView,
    InstructorStudentsListView,
    InstructorSubmitCourseView,
)

urlpatterns = [
    path("", CourseListCreateView.as_view(), name="course_list_create"),
    path("my-courses/", InstructorCourseListView.as_view(), name="instructor_courses"),
    path("instructor/students/", InstructorStudentsListView.as_view(), name="instructor_students"),
    path("admin/all/", AdminCourseListView.as_view(), name="admin_course_list"),
    path("admin/<int:pk>/approve/", AdminApproveCourseView.as_view(), name="admin_course_approve"),
    path("admin/<int:pk>/reject/", AdminRejectCourseView.as_view(), name="admin_course_reject"),
    path("admin/<int:pk>/unpublish/", AdminUnpublishCourseView.as_view(), name="admin_course_unpublish"),
    path("sections/reorder/", SectionReorderView.as_view(), name="section_reorder"),
    path("lessons/reorder/", LessonReorderView.as_view(), name="lesson_reorder"),
    path("sections/<int:section_id>/", CourseSectionDetailView.as_view(), name="section_detail"),
    path("sections/<int:section_id>/lessons/", SectionLessonCreateView.as_view(), name="section_lesson_create"),
    path("lessons/<int:lesson_id>/", LessonDetailView.as_view(), name="lesson_detail"),
    path("lessons/<int:lesson_id>/preview/", PublicPreviewLessonView.as_view(), name="lesson_preview"),
    path("<int:course_id>/curriculum/", CourseCurriculumView.as_view(), name="course_curriculum"),
    path("<int:course_id>/sections/", CourseSectionCreateView.as_view(), name="course_section_create"),
    path("<int:pk>/", CourseDetailView.as_view(), name="course_detail"),
    path("<int:pk>/submit/", InstructorSubmitCourseView.as_view(), name="course_submit"),
]
