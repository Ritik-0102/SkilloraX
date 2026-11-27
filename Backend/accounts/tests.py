from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import OperationalError
from django.test import TestCase
from rest_framework.test import APIClient

User = get_user_model()


class AuthenticationTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def _register_user(self, username, email, role="learner", password="StrongPass!239"):
        return self.client.post(
            "/api/auth/register/",
            {
                "username": username,
                "email": email,
                "display_name": username.title(),
                "role": role,
                "password": password,
                "password_confirm": password,
            },
            format="json",
        )

    def test_health_endpoint(self):
        response = self.client.get("/api/health/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "ok")
        self.assertEqual(response.data["database"], "connected")

    @patch("accounts.views.connection.cursor", side_effect=OperationalError("secret_db_uri_must_not_leak"))
    def test_health_endpoint_returns_503_when_database_unavailable(self, _mock_cursor):
        response = self.client.get("/api/health/")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.data["status"], "degraded")
        self.assertEqual(response.data["database"], "unavailable")
        self.assertNotIn("secret_db_uri_must_not_leak", str(response.data))

    def test_register_learner_and_access_me(self):
        response = self._register_user("learner1", "learner1@example.com", role="learner")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["user"]["role"], "learner")
        self.assertEqual(response.data["user"]["effective_role"], "learner")
        self.assertFalse(response.data["user"]["is_staff"])

        access = response.data["tokens"]["access"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        me = self.client.get("/api/auth/me/")
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.data["user"]["username"], "learner1")

    def test_register_instructor(self):
        response = self._register_user("instructor1", "inst1@example.com", role="instructor")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["user"]["role"], "instructor")
        self.assertEqual(response.data["user"]["effective_role"], "instructor")
        self.assertFalse(response.data["user"]["is_staff"])

    def test_duplicate_email_is_rejected_case_insensitively(self):
        first = self._register_user("learner_a", "DupUser@Example.com", role="learner")
        self.assertEqual(first.status_code, 201)
        second = self._register_user("learner_b", "dupuser@example.com", role="learner")
        self.assertEqual(second.status_code, 400)
        self.assertIn("email", second.data)

    def test_password_mismatch_is_rejected(self):
        response = self.client.post(
            "/api/auth/register/",
            {
                "username": "learner2",
                "email": "learner2@example.com",
                "role": "learner",
                "password": "StrongPass!239",
                "password_confirm": "DifferentPass!239",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("password_confirm", response.data)

    def test_register_admin_role_is_rejected(self):
        response = self.client.post(
            "/api/auth/register/",
            {
                "username": "wannabe_admin",
                "email": "admin_try@example.com",
                "display_name": "Admin Try",
                "role": "admin",
                "is_staff": True,
                "is_superuser": True,
                "password": "StrongPass!239",
                "password_confirm": "StrongPass!239",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("role", response.data)
        self.assertFalse(User.objects.filter(username="wannabe_admin").exists())

    def test_login_with_username_and_email_succeeds(self):
        self._register_user("learner_login", "loginuser@example.com", role="learner")

        by_username = self.client.post(
            "/api/auth/login/",
            {"username": "learner_login", "password": "StrongPass!239"},
            format="json",
        )
        self.assertEqual(by_username.status_code, 200)
        self.assertIn("access", by_username.data["tokens"])

        by_email = self.client.post(
            "/api/auth/login/",
            {"username": "LOGINUSER@example.com", "password": "StrongPass!239"},
            format="json",
        )
        self.assertEqual(by_email.status_code, 200)
        self.assertEqual(by_email.data["user"]["username"], "learner_login")

    def test_login_rejects_wrong_password(self):
        User.objects.create_user(
            username="learner3", email="learner3@example.com", password="StrongPass!239"
        )
        response = self.client.post(
            "/api/auth/login/",
            {"username": "learner3", "password": "wrong-password"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_role_dashboard_permissions(self):
        learner_res = self._register_user("role_learner", "rlearner@example.com", role="learner")
        learner_token = learner_res.data["tokens"]["access"]

        inst_res = self._register_user("role_inst", "rinst@example.com", role="instructor")
        inst_token = inst_res.data["tokens"]["access"]

        User.objects.create_superuser(
            username="site_admin", email="siteadmin@example.com", password="AdminStrong!239"
        )
        admin_res = self.client.post(
            "/api/auth/login/",
            {"username": "site_admin", "password": "AdminStrong!239"},
            format="json",
        )
        self.assertEqual(admin_res.status_code, 200)
        self.assertEqual(admin_res.data["user"]["effective_role"], "admin")
        admin_token = admin_res.data["tokens"]["access"]

        # Unauthenticated access is rejected (401)
        self.client.credentials()
        self.assertEqual(self.client.get("/api/auth/learner/access/").status_code, 401)
        self.assertEqual(self.client.get("/api/auth/instructor/access/").status_code, 401)
        self.assertEqual(self.client.get("/api/auth/admin/access/").status_code, 401)

        # Learner permissions
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {learner_token}")
        self.assertEqual(self.client.get("/api/auth/learner/access/").status_code, 200)
        self.assertEqual(self.client.get("/api/auth/instructor/access/").status_code, 403)
        self.assertEqual(self.client.get("/api/auth/admin/access/").status_code, 403)

        # Instructor permissions
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {inst_token}")
        self.assertEqual(self.client.get("/api/auth/instructor/access/").status_code, 200)
        self.assertEqual(self.client.get("/api/auth/learner/access/").status_code, 403)
        self.assertEqual(self.client.get("/api/auth/admin/access/").status_code, 403)

        # Admin permissions
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {admin_token}")
        self.assertEqual(self.client.get("/api/auth/admin/access/").status_code, 200)
        self.assertEqual(self.client.get("/api/auth/learner/access/").status_code, 403)
        self.assertEqual(self.client.get("/api/auth/instructor/access/").status_code, 403)

    def test_token_refresh_and_logout_revocation(self):
        reg = self._register_user("logout_user", "logout@example.com", role="learner")
        access = reg.data["tokens"]["access"]
        refresh = reg.data["tokens"]["refresh"]

        # Valid refresh issues a working new access token
        refresh_res = self.client.post("/api/auth/refresh/", {"refresh": refresh}, format="json")
        self.assertEqual(refresh_res.status_code, 200)
        new_access = refresh_res.data["access"]
        new_refresh = refresh_res.data.get("refresh", refresh)

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {new_access}")
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 200)

        # Logout revokes both refresh and access tokens
        logout_res = self.client.post(
            "/api/auth/logout/", {"refresh": new_refresh}, format="json"
        )
        self.assertEqual(logout_res.status_code, 200)
        self.assertTrue(logout_res.data["revoked"])

        # Accessing protected endpoints with old access tokens fails (401)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {new_access}")
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 401)
        self.assertEqual(self.client.get("/api/auth/learner/access/").status_code, 401)

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 401)

        # Refreshing with the revoked/blacklisted refresh token fails (401)
        self.client.credentials()
        bad_refresh = self.client.post(
            "/api/auth/refresh/", {"refresh": new_refresh}, format="json"
        )
        self.assertEqual(bad_refresh.status_code, 401)
