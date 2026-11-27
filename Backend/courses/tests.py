from decimal import Decimal
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from rest_framework.test import APIClient

from .models import Course

User = get_user_model()


class CourseModelTests(TestCase):
    def setUp(self):
        self.instructor = User.objects.create_user(
            username="model_inst",
            email="model_inst@example.com",
            password="StrongPass!239",
            role=User.Role.INSTRUCTOR,
            display_name="Model Instructor",
        )

    def _create_course(self, title="Python Fundamentals", **kwargs):
        defaults = {
            "title": title,
            "short_description": "Learn Python fundamentals from scratch.",
            "description": "A comprehensive introduction to Python programming, data types, and functions.",
            "instructor": self.instructor,
            "category": "Python",
            "difficulty_level": Course.DifficultyLevel.BEGINNER,
            "price": Decimal("1499.00"),
            "duration": "24h",
        }
        defaults.update(kwargs)
        return Course.objects.create(**defaults)

    def test_course_creation_and_unique_slug_generation(self):
        c1 = self._create_course("Django Mastery")
        c2 = self._create_course("Django Mastery")
        self.assertEqual(c1.slug, "django-mastery")
        self.assertEqual(c2.slug, "django-mastery-2")
        self.assertEqual(c1.instructor, self.instructor)
        self.assertEqual(self.instructor.courses.count(), 2)

    def test_valid_and_invalid_status_transitions(self):
        course = self._create_course("Transition Course")
        self.assertTrue(course.can_transition_to(Course.Status.PENDING_REVIEW))
        self.assertFalse(course.can_transition_to(Course.Status.PUBLISHED))

        course.status = Course.Status.PUBLISHED
        with self.assertRaises(ValidationError):
            course.clean()


class CourseAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.learner = User.objects.create_user(
            username="learner_u",
            email="learner_u@example.com",
            password="StrongPass!239",
            role=User.Role.LEARNER,
            display_name="Learner User",
        )
        self.inst1 = User.objects.create_user(
            username="inst_one",
            email="inst1@example.com",
            password="StrongPass!239",
            role=User.Role.INSTRUCTOR,
            display_name="Instructor One",
        )
        self.inst2 = User.objects.create_user(
            username="inst_two",
            email="inst2@example.com",
            password="StrongPass!239",
            role=User.Role.INSTRUCTOR,
            display_name="Instructor Two",
        )
        self.admin = User.objects.create_superuser(
            username="admin_u",
            email="admin_u@example.com",
            password="AdminStrong!239",
            display_name="Platform Admin",
        )

    def _auth_as(self, username, password):
        res = self.client.post(
            "/api/auth/login/",
            {"username": username, "password": password},
            format="json",
        )
        self.assertEqual(res.status_code, 200)
        token = res.data["tokens"]["access"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def _course_payload(self, title="Full-Stack Python Bootcamp", **overrides):
        data = {
            "title": title,
            "short_description": "Build modern web APIs and apps using Python and Django.",
            "description": "Hands-on course covering Python, Django REST Framework, PostgreSQL, and deployment.",
            "category": "Python",
            "difficulty_level": "intermediate",
            "price": "1999.00",
            "duration": "40h",
            "prerequisites": "Basic programming concepts",
            "learning_outcomes": "Build production REST APIs",
        }
        data.update(overrides)
        return data

    def test_permissions_and_public_visibility(self):
        # Unauthenticated cannot create or view instructor/admin endpoints
        self.client.credentials()
        self.assertEqual(self.client.post("/api/courses/", self._course_payload(), format="json").status_code, 401)
        self.assertEqual(self.client.get("/api/courses/my-courses/").status_code, 401)
        self.assertEqual(self.client.get("/api/courses/admin/all/").status_code, 401)

        # Learner cannot create courses
        self._auth_as("learner_u", "StrongPass!239")
        self.assertEqual(self.client.post("/api/courses/", self._course_payload(), format="json").status_code, 403)
        self.assertEqual(self.client.get("/api/courses/my-courses/").status_code, 403)
        self.assertEqual(self.client.get("/api/courses/admin/all/").status_code, 403)

        # Instructor 1 creates a draft (cannot force status='published')
        self._auth_as("inst_one", "StrongPass!239")
        create_res = self.client.post(
            "/api/courses/",
            self._course_payload(status="published"),
            format="json",
        )
        self.assertEqual(create_res.status_code, 201)
        course_id = create_res.data["course"]["id"]
        self.assertEqual(create_res.data["course"]["status"], Course.Status.DRAFT)

        # Draft is hidden from public list & public detail
        self.client.credentials()
        pub_list = self.client.get("/api/courses/")
        self.assertEqual(pub_list.status_code, 200)
        self.assertEqual(pub_list.data["count"], 0)
        self.assertEqual(self.client.get(f"/api/courses/{course_id}/").status_code, 404)

        # Instructor 2 cannot view draft, edit, delete, or submit Instructor 1's course
        self._auth_as("inst_two", "StrongPass!239")
        self.assertEqual(self.client.get(f"/api/courses/{course_id}/").status_code, 404)
        self.assertEqual(
            self.client.patch(f"/api/courses/{course_id}/", {"title": "Hijacked Title"}, format="json").status_code,
            403,
        )
        self.assertEqual(self.client.delete(f"/api/courses/{course_id}/").status_code, 403)
        self.assertEqual(self.client.post(f"/api/courses/{course_id}/submit/").status_code, 403)

        # Instructor 1 cannot approve or access admin course endpoints
        self._auth_as("inst_one", "StrongPass!239")
        self.assertEqual(self.client.get("/api/courses/admin/all/").status_code, 403)
        self.assertEqual(self.client.post(f"/api/courses/admin/{course_id}/approve/").status_code, 403)

    def test_full_course_approval_rejection_resubmission_and_unpublish_workflow(self):
        self._auth_as("inst_one", "StrongPass!239")
        c_res = self.client.post("/api/courses/", self._course_payload("React & Next.js Pro", category="Web Development"), format="json")
        self.assertEqual(c_res.status_code, 201)
        cid = c_res.data["course"]["id"]

        # Edit draft
        edit_res = self.client.patch(f"/api/courses/{cid}/", {"price": "2499.00"}, format="json")
        self.assertEqual(edit_res.status_code, 200)
        self.assertEqual(edit_res.data["course"]["price"], "2499.00")

        # Submit draft -> pending_review
        sub_res = self.client.post(f"/api/courses/{cid}/submit/")
        self.assertEqual(sub_res.status_code, 200)
        self.assertEqual(sub_res.data["course"]["status"], Course.Status.PENDING_REVIEW)

        # Cannot edit or delete while pending review
        self.assertEqual(self.client.patch(f"/api/courses/{cid}/", {"price": "999.00"}, format="json").status_code, 400)
        self.assertEqual(self.client.delete(f"/api/courses/{cid}/").status_code, 400)

        # Pending course still hidden publicly
        self.client.credentials()
        self.assertEqual(self.client.get("/api/courses/").data["count"], 0)

        # Admin reviews & rejects without reason -> 400
        self._auth_as("admin_u", "AdminStrong!239")
        admin_all = self.client.get("/api/courses/admin/all/")
        self.assertEqual(admin_all.status_code, 200)
        self.assertEqual(admin_all.data["stats"]["pending_review"], 1)

        bad_reject = self.client.post(f"/api/courses/admin/{cid}/reject/", {"rejection_reason": ""}, format="json")
        self.assertEqual(bad_reject.status_code, 400)

        # Admin rejects with reason
        rej_res = self.client.post(
            f"/api/courses/admin/{cid}/reject/",
            {"rejection_reason": "Please add a clearer syllabus in the description."},
            format="json",
        )
        self.assertEqual(rej_res.status_code, 200)
        self.assertEqual(rej_res.data["course"]["status"], Course.Status.REJECTED)

        # Instructor views rejection reason, updates, and resubmits
        self._auth_as("inst_one", "StrongPass!239")
        my_res = self.client.get("/api/courses/my-courses/")
        self.assertEqual(my_res.status_code, 200)
        self.assertEqual(my_res.data["stats"]["rejected"], 1)
        self.assertEqual(
            my_res.data["results"][0]["rejection_reason"],
            "Please add a clearer syllabus in the description.",
        )

        self.assertEqual(
            self.client.patch(
                f"/api/courses/{cid}/",
                {"description": "Updated comprehensive syllabus with 12 modules and capstone project."},
                format="json",
            ).status_code,
            200,
        )
        resub = self.client.post(f"/api/courses/{cid}/submit/")
        self.assertEqual(resub.status_code, 200)
        self.assertEqual(resub.data["course"]["status"], Course.Status.PENDING_REVIEW)
        self.assertEqual(resub.data["course"]["rejection_reason"], "")

        # Admin approves -> published
        self._auth_as("admin_u", "AdminStrong!239")
        app_res = self.client.post(f"/api/courses/admin/{cid}/approve/")
        self.assertEqual(app_res.status_code, 200)
        self.assertEqual(app_res.data["course"]["status"], Course.Status.PUBLISHED)
        self.assertIsNotNone(app_res.data["course"]["published_at"])

        # Public user can now see course in list & detail
        self.client.credentials()
        pub_res = self.client.get("/api/courses/")
        self.assertEqual(pub_res.status_code, 200)
        self.assertEqual(pub_res.data["count"], 1)
        self.assertEqual(pub_res.data["results"][0]["id"], cid)
        detail_res = self.client.get(f"/api/courses/{cid}/")
        self.assertEqual(detail_res.status_code, 200)
        self.assertNotIn("rejection_reason", detail_res.data["course"])

        # Admin unpublishes -> hidden from public again
        self._auth_as("admin_u", "AdminStrong!239")
        unpub_res = self.client.post(f"/api/courses/admin/{cid}/unpublish/")
        self.assertEqual(unpub_res.status_code, 200)
        self.assertEqual(unpub_res.data["course"]["status"], Course.Status.DRAFT)

        self.client.credentials()
        self.assertEqual(self.client.get("/api/courses/").data["count"], 0)

        # Instructor can delete their own draft
        self._auth_as("inst_one", "StrongPass!239")
        del_res = self.client.delete(f"/api/courses/{cid}/")
        self.assertEqual(del_res.status_code, 200)
        self.assertEqual(Course.objects.filter(pk=cid).count(), 0)

    def test_public_search_filtering_sorting_and_pagination(self):
        Course.objects.create(
            title="Beginner Python",
            short_description="Introductory Python programming course.",
            description="Learn variables, loops, and functions in Python step by step.",
            instructor=self.inst1,
            category="Python",
            difficulty_level=Course.DifficultyLevel.BEGINNER,
            price=Decimal("999.00"),
            duration="20h",
            status=Course.Status.PUBLISHED,
        )
        Course.objects.create(
            title="Advanced AI Systems",
            short_description="Deep learning architectures in production.",
            description="Build scalable neural networks and inference pipelines with PyTorch.",
            instructor=self.inst1,
            category="AI & Machine Learning",
            difficulty_level=Course.DifficultyLevel.ADVANCED,
            price=Decimal("3499.00"),
            duration="60h",
            status=Course.Status.PUBLISHED,
        )
        Course.objects.create(
            title="Intermediate Django APIs",
            short_description="REST APIs with Django and PostgreSQL.",
            description="Design secure REST endpoints with Django REST Framework and JWT.",
            instructor=self.inst2,
            category="Python",
            difficulty_level=Course.DifficultyLevel.INTERMEDIATE,
            price=Decimal("1999.00"),
            duration="35h",
            status=Course.Status.PUBLISHED,
        )
        Course.objects.create(
            title="Hidden Draft Course",
            short_description="Should never be returned publicly.",
            description="Internal draft content not yet submitted for review.",
            instructor=self.inst1,
            category="Python",
            difficulty_level=Course.DifficultyLevel.BEGINNER,
            price=Decimal("500.00"),
            duration="10h",
            status=Course.Status.DRAFT,
        )

        self.client.credentials()
        # Category filter
        py = self.client.get("/api/courses/?category=Python")
        self.assertEqual(py.status_code, 200)
        self.assertEqual(py.data["count"], 2)

        # Difficulty filter
        adv = self.client.get("/api/courses/?difficulty=advanced")
        self.assertEqual(adv.status_code, 200)
        self.assertEqual(adv.data["count"], 1)
        self.assertEqual(adv.data["results"][0]["title"], "Advanced AI Systems")

        # Search
        search = self.client.get("/api/courses/?search=Django")
        self.assertEqual(search.status_code, 200)
        self.assertEqual(search.data["count"], 1)

        # Sort by price ascending & descending
        asc = self.client.get("/api/courses/?sort=price_asc")
        self.assertEqual([c["price"] for c in asc.data["results"]], ["999.00", "1999.00", "3499.00"])
        desc = self.client.get("/api/courses/?sort=price_desc")
        self.assertEqual([c["price"] for c in desc.data["results"]], ["3499.00", "1999.00", "999.00"])

        # Pagination
        p1 = self.client.get("/api/courses/?page=1&page_size=2&sort=price_asc")
        self.assertEqual(p1.status_code, 200)
        self.assertEqual(p1.data["count"], 3)
        self.assertEqual(len(p1.data["results"]), 2)
        self.assertIsNotNone(p1.data["next"])
        p2 = self.client.get("/api/courses/?page=2&page_size=2&sort=price_asc")
        self.assertEqual(len(p2.data["results"]), 1)
        self.assertIsNone(p2.data["next"])
