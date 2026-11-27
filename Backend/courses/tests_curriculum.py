from decimal import Decimal
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from rest_framework.test import APIClient

from .models import Course, CourseSection, Enrollment, Lesson, LessonProgress

User = get_user_model()


class CurriculumAndEnrollmentModelTests(TestCase):
    def setUp(self):
        self.instructor = User.objects.create_user(
            username="curr_inst",
            email="curr_inst@example.com",
            password="StrongPass!239",
            role=User.Role.INSTRUCTOR,
        )
        self.learner = User.objects.create_user(
            username="curr_learner",
            email="curr_learner@example.com",
            password="StrongPass!239",
            role=User.Role.LEARNER,
        )
        self.course = Course.objects.create(
            title="Free Python Course",
            short_description="Learn Python basics for free.",
            description="Complete beginner Python curriculum with structured sections and lessons.",
            instructor=self.instructor,
            category="Python",
            difficulty_level=Course.DifficultyLevel.BEGINNER,
            price=Decimal("0.00"),
            duration="10h",
            status=Course.Status.PUBLISHED,
        )

    def test_section_and_lesson_creation_ordering_and_validation(self):
        s2 = CourseSection.objects.create(course=self.course, title="Control Flow", order=2)
        s1 = CourseSection.objects.create(course=self.course, title="Getting Started", order=1)
        sections = list(self.course.sections.all())
        self.assertEqual([s.id for s in sections], [s1.id, s2.id])

        l2 = Lesson.objects.create(
            section=s1,
            title="Notes",
            lesson_type=Lesson.LessonType.TEXT,
            content="# Setup Notes\nInstall Python 3.12.",
            order=2,
        )
        l1 = Lesson.objects.create(
            section=s1,
            title="Welcome Video",
            lesson_type=Lesson.LessonType.VIDEO,
            video_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            duration_minutes=5,
            order=1,
            is_preview=True,
        )
        self.assertEqual([l.id for l in s1.lessons.all()], [l1.id, l2.id])

        bad_video = Lesson(section=s1, title="Broken Video", lesson_type=Lesson.LessonType.VIDEO, video_url="")
        with self.assertRaises(ValidationError):
            bad_video.clean()

    def test_enrollment_and_lesson_progress_uniqueness(self):
        sec = CourseSection.objects.create(course=self.course, title="Module 1", order=1)
        les = Lesson.objects.create(
            section=sec,
            title="Lesson 1",
            lesson_type=Lesson.LessonType.TEXT,
            content="Lesson body content",
            order=1,
        )
        enrollment = Enrollment.objects.create(learner=self.learner, course=self.course)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Enrollment.objects.create(learner=self.learner, course=self.course)

        LessonProgress.objects.create(enrollment=enrollment, lesson=les, is_completed=True)
        with self.assertRaises(IntegrityError), transaction.atomic():
            LessonProgress.objects.create(enrollment=enrollment, lesson=les, is_completed=True)


class CurriculumAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.inst1 = User.objects.create_user(
            username="curr_i1", email="curr_i1@example.com", password="StrongPass!239", role=User.Role.INSTRUCTOR
        )
        self.inst2 = User.objects.create_user(
            username="curr_i2", email="curr_i2@example.com", password="StrongPass!239", role=User.Role.INSTRUCTOR
        )
        self.learner = User.objects.create_user(
            username="curr_l1", email="curr_l1@example.com", password="StrongPass!239", role=User.Role.LEARNER
        )
        self.course = Course.objects.create(
            title="Curriculum Course",
            short_description="Structured curriculum course for API testing.",
            description="Full curriculum course description covering sections, lessons, and ordering.",
            instructor=self.inst1,
            category="Web Development",
            difficulty_level=Course.DifficultyLevel.INTERMEDIATE,
            price=Decimal("0.00"),
            duration="15h",
            status=Course.Status.PUBLISHED,
        )

    def _auth(self, username):
        res = self.client.post("/api/auth/login/", {"username": username, "password": "StrongPass!239"}, format="json")
        self.assertEqual(res.status_code, 200)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {res.data['tokens']['access']}")

    def test_instructor_curriculum_crud_reorder_and_ownership(self):
        # Learner cannot create sections
        self._auth("curr_l1")
        self.assertEqual(
            self.client.post(f"/api/courses/{self.course.id}/sections/", {"title": "Sec 1"}, format="json").status_code,
            403,
        )

        # Instructor 1 creates two sections and lessons
        self._auth("curr_i1")
        s1 = self.client.post(f"/api/courses/{self.course.id}/sections/", {"title": "Intro"}, format="json")
        self.assertEqual(s1.status_code, 201)
        s2 = self.client.post(f"/api/courses/{self.course.id}/sections/", {"title": "Core"}, format="json")
        self.assertEqual(s2.status_code, 201)
        s1_id, s2_id = s1.data["section"]["id"], s2.data["section"]["id"]

        l1 = self.client.post(
            f"/api/courses/sections/{s1_id}/lessons/",
            {
                "title": "Welcome Video",
                "lesson_type": "video",
                "video_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                "duration_minutes": 6,
                "is_preview": True,
            },
            format="json",
        )
        self.assertEqual(l1.status_code, 201)
        l2 = self.client.post(
            f"/api/courses/sections/{s1_id}/lessons/",
            {
                "title": "Course Handbook",
                "lesson_type": "text",
                "content": "# Welcome\nRead this before starting.",
                "duration_minutes": 4,
                "is_preview": False,
            },
            format="json",
        )
        self.assertEqual(l2.status_code, 201)
        l1_id, l2_id = l1.data["lesson"]["id"], l2.data["lesson"]["id"]

        # Update lesson
        upd = self.client.patch(f"/api/courses/lessons/{l2_id}/", {"title": "Updated Handbook"}, format="json")
        self.assertEqual(upd.status_code, 200)
        self.assertEqual(upd.data["lesson"]["title"], "Updated Handbook")

        # Reorder sections & lessons
        r_sec = self.client.post(
            "/api/courses/sections/reorder/",
            {"course_id": self.course.id, "section_ids": [s2_id, s1_id]},
            format="json",
        )
        self.assertEqual(r_sec.status_code, 200)
        self.assertEqual([s["id"] for s in r_sec.data["sections"]], [s2_id, s1_id])

        r_les = self.client.post(
            "/api/courses/lessons/reorder/",
            {"section_id": s1_id, "lesson_ids": [l2_id, l1_id]},
            format="json",
        )
        self.assertEqual(r_les.status_code, 200)
        self.assertEqual([l["id"] for l in r_les.data["lessons"]], [l2_id, l1_id])

        # Instructor 2 cannot modify Instructor 1's sections or lessons
        self._auth("curr_i2")
        self.assertEqual(
            self.client.patch(f"/api/courses/sections/{s1_id}/", {"title": "Hack"}, format="json").status_code,
            403,
        )
        self.assertEqual(
            self.client.patch(f"/api/courses/lessons/{l1_id}/", {"title": "Hack"}, format="json").status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                "/api/courses/sections/reorder/",
                {"course_id": self.course.id, "section_ids": [s1_id, s2_id]},
                format="json",
            ).status_code,
            403,
        )

        # Public syllabus conceals non-preview lesson content/urls while exposing preview lesson
        self.client.credentials()
        pub_curr = self.client.get(f"/api/courses/{self.course.id}/curriculum/")
        self.assertEqual(pub_curr.status_code, 200)
        s1_pub = next(s for s in pub_curr.data["sections"] if s["id"] == s1_id)
        l_preview = next(l for l in s1_pub["lessons"] if l["id"] == l1_id)
        l_locked = next(l for l in s1_pub["lessons"] if l["id"] == l2_id)
        self.assertTrue(l_preview["video_url"])
        self.assertEqual(l_locked["content"], "")


class LearnerEnrollmentAndProgressTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.instructor = User.objects.create_user(
            username="lp_inst", email="lp_inst@example.com", password="StrongPass!239", role=User.Role.INSTRUCTOR
        )
        self.learner1 = User.objects.create_user(
            username="lp_l1", email="lp_l1@example.com", password="StrongPass!239", role=User.Role.LEARNER
        )
        self.learner2 = User.objects.create_user(
            username="lp_l2", email="lp_l2@example.com", password="StrongPass!239", role=User.Role.LEARNER
        )
        self.free_course = Course.objects.create(
            title="Free Django Course",
            short_description="Free published Django course for learners.",
            description="Step-by-step Django REST and PostgreSQL course with real projects.",
            instructor=self.instructor,
            category="Python",
            difficulty_level=Course.DifficultyLevel.BEGINNER,
            price=Decimal("0.00"),
            duration="8h",
            status=Course.Status.PUBLISHED,
        )
        self.paid_course = Course.objects.create(
            title="Paid Systems Course",
            short_description="Paid architecture course requiring checkout.",
            description="Deep dive into distributed systems, caching, and scaling architectures.",
            instructor=self.instructor,
            category="Cloud Computing",
            difficulty_level=Course.DifficultyLevel.ADVANCED,
            price=Decimal("2499.00"),
            duration="30h",
            status=Course.Status.PUBLISHED,
        )
        self.draft_course = Course.objects.create(
            title="Draft Course",
            short_description="Unpublished draft course.",
            description="Not published yet and should not allow learner enrollments.",
            instructor=self.instructor,
            category="Python",
            difficulty_level=Course.DifficultyLevel.BEGINNER,
            price=Decimal("0.00"),
            duration="5h",
            status=Course.Status.DRAFT,
        )
        self.sec = CourseSection.objects.create(course=self.free_course, title="Module 1", order=1)
        self.les1 = Lesson.objects.create(
            section=self.sec,
            title="Preview Lesson",
            lesson_type=Lesson.LessonType.VIDEO,
            video_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            duration_minutes=5,
            order=1,
            is_preview=True,
        )
        self.les2 = Lesson.objects.create(
            section=self.sec,
            title="Enrolled Only Lesson",
            lesson_type=Lesson.LessonType.TEXT,
            content="# Deep Dive\nProtected lesson content.",
            duration_minutes=10,
            order=2,
            is_preview=False,
        )

    def _auth(self, username):
        res = self.client.post("/api/auth/login/", {"username": username, "password": "StrongPass!239"}, format="json")
        self.assertEqual(res.status_code, 200)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {res.data['tokens']['access']}")

    def test_enrollment_restrictions_and_preview_access(self):
        # Unauthenticated cannot enroll or view my-learning
        self.client.credentials()
        self.assertEqual(self.client.post("/api/enrollments/", {"course_id": self.free_course.id}, format="json").status_code, 401)
        self.assertEqual(self.client.get("/api/enrollments/my-learning/").status_code, 401)

        # Preview lesson allowed publicly; non-preview lesson rejected
        self.assertEqual(self.client.get(f"/api/courses/lessons/{self.les1.id}/preview/").status_code, 200)
        self.assertEqual(self.client.get(f"/api/courses/lessons/{self.les2.id}/preview/").status_code, 403)

        # Instructor cannot enroll
        self._auth("lp_inst")
        self.assertEqual(self.client.post("/api/enrollments/", {"course_id": self.free_course.id}, format="json").status_code, 403)

        # Learner cannot enroll in paid course (402) or draft course (400)
        self._auth("lp_l1")
        paid_res = self.client.post("/api/enrollments/", {"course_id": self.paid_course.id}, format="json")
        self.assertEqual(paid_res.status_code, 402)
        self.assertTrue(paid_res.data["payment_required"])

        draft_res = self.client.post("/api/enrollments/", {"course_id": self.draft_course.id}, format="json")
        self.assertEqual(draft_res.status_code, 400)

        # Learner enrolls in free published course; duplicate rejected
        enr_res = self.client.post("/api/enrollments/", {"course_id": self.free_course.id}, format="json")
        self.assertEqual(enr_res.status_code, 201)
        self.assertEqual(enr_res.data["enrollment"]["status"], Enrollment.Status.ACTIVE)

        dup_res = self.client.post("/api/enrollments/", {"course_id": self.free_course.id}, format="json")
        self.assertEqual(dup_res.status_code, 400)

    def test_lesson_access_progress_completion_and_isolation(self):
        self._auth("lp_l1")
        enr_res = self.client.post("/api/enrollments/", {"course_id": self.free_course.id}, format="json")
        enrollment_id = enr_res.data["enrollment"]["id"]

        # Learner 1 accesses curriculum & lessons
        curr = self.client.get(f"/api/enrollments/{enrollment_id}/curriculum/")
        self.assertEqual(curr.status_code, 200)
        self.assertEqual(curr.data["progress"]["progress_percentage"], 0)

        l1_detail = self.client.get(f"/api/enrollments/{enrollment_id}/lessons/{self.les1.id}/")
        self.assertEqual(l1_detail.status_code, 200)
        self.assertEqual(l1_detail.data["progress"]["last_accessed_lesson_id"], self.les1.id)

        # Complete lesson 1 -> 50%
        c1 = self.client.post(f"/api/enrollments/{enrollment_id}/lessons/{self.les1.id}/complete/", {}, format="json")
        self.assertEqual(c1.status_code, 200)
        self.assertEqual(c1.data["progress"]["completed_lessons"], 1)
        self.assertEqual(c1.data["progress"]["total_lessons"], 2)
        self.assertEqual(c1.data["progress"]["progress_percentage"], 50)
        self.assertEqual(c1.data["enrollment_status"], Enrollment.Status.ACTIVE)

        # Idempotent re-completion does not duplicate LessonProgress
        c1_again = self.client.post(f"/api/enrollments/{enrollment_id}/lessons/{self.les1.id}/complete/", {}, format="json")
        self.assertEqual(c1_again.status_code, 200)
        self.assertEqual(LessonProgress.objects.filter(enrollment_id=enrollment_id, lesson=self.les1).count(), 1)

        # Complete lesson 2 -> 100% and enrollment marked completed
        c2 = self.client.post(f"/api/enrollments/{enrollment_id}/lessons/{self.les2.id}/complete/", {}, format="json")
        self.assertEqual(c2.status_code, 200)
        self.assertEqual(c2.data["progress"]["progress_percentage"], 100)
        self.assertEqual(c2.data["enrollment_status"], Enrollment.Status.COMPLETED)
        self.assertIsNotNone(c2.data["progress"]["completed_at"])

        # My Learning reflects completed course
        my_learning = self.client.get("/api/enrollments/my-learning/")
        self.assertEqual(my_learning.status_code, 200)
        self.assertEqual(my_learning.data["summary"]["completed_count"], 1)
        self.assertEqual(my_learning.data["results"][0]["progress"]["progress_percentage"], 100)

        # Another learner & instructor cannot access or update Learner 1's enrollment/progress
        self._auth("lp_l2")
        self.assertEqual(self.client.get(f"/api/enrollments/{enrollment_id}/").status_code, 403)
        self.assertEqual(self.client.get(f"/api/enrollments/{enrollment_id}/curriculum/").status_code, 403)
        self.assertEqual(self.client.get(f"/api/enrollments/{enrollment_id}/lessons/{self.les1.id}/").status_code, 403)
        self.assertEqual(
            self.client.post(f"/api/enrollments/{enrollment_id}/lessons/{self.les1.id}/complete/", {}, format="json").status_code,
            403,
        )

        self._auth("lp_inst")
        self.assertEqual(self.client.get(f"/api/enrollments/{enrollment_id}/").status_code, 403)

    def test_zero_lesson_course_progress_safe(self):
        empty_course = Course.objects.create(
            title="Zero Lesson Course",
            short_description="Free course with zero lessons yet.",
            description="Published course before sections are added to verify zero-division safety.",
            instructor=self.instructor,
            category="Python",
            difficulty_level=Course.DifficultyLevel.BEGINNER,
            price=Decimal("0.00"),
            duration="2h",
            status=Course.Status.PUBLISHED,
        )
        self._auth("lp_l1")
        enr = self.client.post("/api/enrollments/", {"course_id": empty_course.id}, format="json")
        self.assertEqual(enr.status_code, 201)
        eid = enr.data["enrollment"]["id"]
        prog = self.client.get(f"/api/enrollments/{eid}/progress/")
        self.assertEqual(prog.status_code, 200)
        self.assertEqual(prog.data["progress"]["total_lessons"], 0)
        self.assertEqual(prog.data["progress"]["progress_percentage"], 0)
