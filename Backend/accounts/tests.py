from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

class AuthenticationTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_register_and_access_me(self):
        response = self.client.post("/api/auth/register/", {
            "username": "learner1",
            "email": "learner1@example.com",
            "display_name": "Learner One",
            "role": "learner",
            "password": "StrongPass!239",
            "password_confirm": "StrongPass!239",
        }, format="json")
        self.assertEqual(response.status_code, 201)
        access = response.data["tokens"]["access"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        me = self.client.get("/api/auth/me/")
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.data["user"]["username"], "learner1")

    def test_password_mismatch_is_rejected(self):
        response = self.client.post("/api/auth/register/", {
            "username": "learner2",
            "email": "learner2@example.com",
            "role": "learner",
            "password": "StrongPass!239",
            "password_confirm": "DifferentPass!239",
        }, format="json")
        self.assertEqual(response.status_code, 400)

    def test_login_rejects_wrong_password(self):
        get_user_model().objects.create_user(
            username="learner3", email="learner3@example.com", password="StrongPass!239"
        )
        response = self.client.post("/api/auth/login/", {
            "username": "learner3", "password": "wrong-password"
        }, format="json")
        self.assertEqual(response.status_code, 400)
