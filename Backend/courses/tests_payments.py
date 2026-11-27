from datetime import timedelta
from decimal import Decimal
import hashlib
import hmac
import json
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import resolve, reverse
from django.utils import timezone
from rest_framework.test import APIClient

from .models import Course, CourseSection, Enrollment, Lesson, LessonProgress, Payment, RazorpayWebhookEvent
from .payment_views import InstructorEarningsView

User = get_user_model()

TEST_RZ_SETTINGS = {
    "RAZORPAY_ENABLED": True,
    "RAZORPAY_KEY_ID": "rzp_test_skillorax123",
    "RAZORPAY_KEY_SECRET": "test_secret_key_for_unit_tests",
    "RAZORPAY_WEBHOOK_SECRET": "test_webhook_secret_for_unit_tests",
    "RAZORPAY_CURRENCY": "INR",
}


def make_payment_signature(order_id, payment_id, secret=TEST_RZ_SETTINGS["RAZORPAY_KEY_SECRET"]):
    payload = f"{order_id}|{payment_id}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()


def make_webhook_signature(raw_body, secret=TEST_RZ_SETTINGS["RAZORPAY_WEBHOOK_SECRET"]):
    return hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()


@override_settings(**TEST_RZ_SETTINGS)
class RazorpayPaymentTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.learner1 = User.objects.create_user(
            username="pay_learner1",
            email="pay_learner1@example.com",
            password="StrongPass!239",
            role=User.Role.LEARNER,
            display_name="Pay Learner One",
        )
        self.learner2 = User.objects.create_user(
            username="pay_learner2",
            email="pay_learner2@example.com",
            password="StrongPass!239",
            role=User.Role.LEARNER,
            display_name="Pay Learner Two",
        )
        self.instructor = User.objects.create_user(
            username="pay_inst",
            email="pay_inst@example.com",
            password="StrongPass!239",
            role=User.Role.INSTRUCTOR,
            display_name="Pay Instructor",
        )
        self.admin = User.objects.create_superuser(
            username="pay_admin",
            email="pay_admin@example.com",
            password="AdminStrong!239",
            display_name="Pay Admin",
        )

        self.paid_course = Course.objects.create(
            title="Paid Full-Stack Django",
            short_description="Build production Django applications.",
            description="Complete paid backend architecture and Razorpay integration course.",
            instructor=self.instructor,
            category="Python",
            difficulty_level=Course.DifficultyLevel.INTERMEDIATE,
            price=Decimal("1998.00"),
            duration="30h",
            status=Course.Status.PUBLISHED,
        )
        self.free_course = Course.objects.create(
            title="Free Python Basics",
            short_description="Free introductory Python course.",
            description="Learn basic Python syntax, loops, and functions for free.",
            instructor=self.instructor,
            category="Python",
            difficulty_level=Course.DifficultyLevel.BEGINNER,
            price=Decimal("0.00"),
            duration="8h",
            status=Course.Status.PUBLISHED,
        )
        self.draft_course = Course.objects.create(
            title="Draft Paid Course",
            short_description="Not yet published paid course.",
            description="Draft course that must never accept checkout orders.",
            instructor=self.instructor,
            category="Python",
            difficulty_level=Course.DifficultyLevel.ADVANCED,
            price=Decimal("2999.00"),
            duration="40h",
            status=Course.Status.DRAFT,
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

    def _mock_client(self, order_id="order_test_001", payment_payload=None):
        mock_instance = MagicMock()
        mock_instance.order.create.return_value = {
            "id": order_id,
            "amount": 199800,
            "currency": "INR",
            "status": "created",
        }
        mock_instance.payment.fetch.return_value = payment_payload or {
            "id": "pay_test_001",
            "order_id": order_id,
            "amount": 199800,
            "currency": "INR",
            "status": "captured",
            "created_at": 1760000000,
        }
        mock_instance.order.payments.return_value = {
            "items": [mock_instance.payment.fetch.return_value]
        }
        return mock_instance

    # ----------------------------------------------------------
    # Order Creation Tests
    # ----------------------------------------------------------
    @patch("courses.payment_services.razorpay.Client")
    def test_order_creation_success_and_backend_amount(self, mock_rz_cls):
        mock_rz = self._mock_client(order_id="order_srv_001")
        mock_rz_cls.return_value = mock_rz

        # Paid enrollment via free endpoint still returns 402
        self._auth_as("pay_learner1", "StrongPass!239")
        blocked = self.client.post(
            "/api/enrollments/",
            {"course_id": self.paid_course.id},
            format="json",
        )
        self.assertEqual(blocked.status_code, 402)

        # Send tampered client amount -> backend ignores it and computes 199800 paise from PostgreSQL
        res = self.client.post(
            "/api/payments/create-order/",
            {"course_id": self.paid_course.id, "amount": 1, "price": "0.01"},
            format="json",
        )
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.data["razorpay_order_id"], "order_srv_001")
        self.assertEqual(res.data["razorpay_key_id"], TEST_RZ_SETTINGS["RAZORPAY_KEY_ID"])
        self.assertEqual(res.data["amount"], 199800)
        self.assertEqual(res.data["currency"], "INR")
        self.assertNotIn("key_secret", json.dumps(res.data).lower())

        sent_payload = mock_rz.order.create.call_args[0][0]
        self.assertEqual(sent_payload["amount"], 199800)
        self.assertEqual(sent_payload["currency"], "INR")

        payment = Payment.objects.get(razorpay_order_id="order_srv_001")
        self.assertEqual(payment.amount, Decimal("1998.00"))
        self.assertEqual(payment.status, Payment.Status.CREATED)
        self.assertIsNone(payment.enrollment)

    def test_order_creation_role_and_auth_restrictions(self):
        self.client.credentials()
        self.assertEqual(
            self.client.post("/api/payments/create-order/", {"course_id": self.paid_course.id}, format="json").status_code,
            401,
        )

        self._auth_as("pay_inst", "StrongPass!239")
        self.assertEqual(
            self.client.post("/api/payments/create-order/", {"course_id": self.paid_course.id}, format="json").status_code,
            403,
        )

        self._auth_as("pay_admin", "AdminStrong!239")
        self.assertEqual(
            self.client.post("/api/payments/create-order/", {"course_id": self.paid_course.id}, format="json").status_code,
            403,
        )

    def test_order_creation_rejects_draft_free_and_duplicate_enrollment(self):
        self._auth_as("pay_learner1", "StrongPass!239")

        # Draft course rejected
        draft_res = self.client.post(
            "/api/payments/create-order/",
            {"course_id": self.draft_course.id},
            format="json",
        )
        self.assertEqual(draft_res.status_code, 400)

        # Free course rejected
        free_res = self.client.post(
            "/api/payments/create-order/",
            {"course_id": self.free_course.id},
            format="json",
        )
        self.assertEqual(free_res.status_code, 400)

        # Already enrolled learner rejected
        Enrollment.objects.create(learner=self.learner1, course=self.paid_course)
        dup_res = self.client.post(
            "/api/payments/create-order/",
            {"course_id": self.paid_course.id},
            format="json",
        )
        self.assertEqual(dup_res.status_code, 400)

    @override_settings(RAZORPAY_KEY_ID="", RAZORPAY_KEY_SECRET="")
    def test_order_creation_missing_credentials_controlled_error(self):
        self._auth_as("pay_learner1", "StrongPass!239")
        res = self.client.post(
            "/api/payments/create-order/",
            {"course_id": self.paid_course.id},
            format="json",
        )
        self.assertEqual(res.status_code, 503)
        self.assertIn("RAZORPAY_KEY_ID", res.data["detail"])
        self.assertEqual(Payment.objects.count(), 0)

    @patch("courses.payment_services.razorpay.Client")
    def test_order_creation_gateway_failure_leaves_no_payment_record(self, mock_rz_cls):
        mock_rz = MagicMock()
        mock_rz.order.create.side_effect = RuntimeError("Network timeout")
        mock_rz_cls.return_value = mock_rz

        self._auth_as("pay_learner1", "StrongPass!239")
        res = self.client.post(
            "/api/payments/create-order/",
            {"course_id": self.paid_course.id},
            format="json",
        )
        self.assertEqual(res.status_code, 502)
        self.assertEqual(Payment.objects.count(), 0)

    # ----------------------------------------------------------
    # Signature & Payment Status Verification Tests
    # ----------------------------------------------------------
    def _create_pending_payment(self, learner=None, order_id="order_ver_001"):
        return Payment.objects.create(
            learner=learner or self.learner1,
            course=self.paid_course,
            razorpay_order_id=order_id,
            amount=self.paid_course.price,
            currency="INR",
            status=Payment.Status.CREATED,
            receipt="srx_test_rcpt",
        )

    @patch("courses.payment_services.razorpay.Client")
    def test_verify_captured_payment_and_idempotency(self, mock_rz_cls):
        payment = self._create_pending_payment(order_id="order_cap_001")
        # Change course price AFTER order creation; verification must use stored Payment.amount!
        self.paid_course.price = Decimal("2499.00")
        self.paid_course.save(update_fields=["price"])

        mock_rz_cls.return_value = self._mock_client(
            order_id="order_cap_001",
            payment_payload={
                "id": "pay_cap_001",
                "order_id": "order_cap_001",
                "amount": 199800,
                "currency": "INR",
                "status": "captured",
                "created_at": 1760000000,
            },
        )
        sig = make_payment_signature("order_cap_001", "pay_cap_001")

        self._auth_as("pay_learner1", "StrongPass!239")
        res1 = self.client.post(
            "/api/payments/verify/",
            {
                "razorpay_order_id": "order_cap_001",
                "razorpay_payment_id": "pay_cap_001",
                "razorpay_signature": sig,
            },
            format="json",
        )
        self.assertEqual(res1.status_code, 200)
        self.assertEqual(res1.data["payment"]["status"], Payment.Status.CAPTURED)
        self.assertEqual(Enrollment.objects.filter(learner=self.learner1, course=self.paid_course).count(), 1)

        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.CAPTURED)
        self.assertEqual(payment.razorpay_payment_id, "pay_cap_001")
        self.assertIsNotNone(payment.enrollment_id)
        self.assertIsNotNone(payment.paid_at)

        # Repeated verification must remain idempotent and not duplicate enrollment
        res2 = self.client.post(
            "/api/payments/verify/",
            {
                "razorpay_order_id": "order_cap_001",
                "razorpay_payment_id": "pay_cap_001",
                "razorpay_signature": sig,
            },
            format="json",
        )
        self.assertEqual(res2.status_code, 200)
        self.assertEqual(Enrollment.objects.filter(learner=self.learner1, course=self.paid_course).count(), 1)

    @patch("courses.payment_services.razorpay.Client")
    def test_verify_rejects_bad_signature_wrong_learner_and_unknown_order(self, mock_rz_cls):
        self._create_pending_payment(learner=self.learner1, order_id="order_sec_001")
        mock_rz_cls.return_value = self._mock_client(order_id="order_sec_001")

        # Incorrect signature
        self._auth_as("pay_learner1", "StrongPass!239")
        bad_sig = self.client.post(
            "/api/payments/verify/",
            {
                "razorpay_order_id": "order_sec_001",
                "razorpay_payment_id": "pay_sec_001",
                "razorpay_signature": "tampered_signature",
            },
            format="json",
        )
        self.assertEqual(bad_sig.status_code, 400)
        self.assertEqual(Enrollment.objects.count(), 0)

        # Unknown order
        unknown = self.client.post(
            "/api/payments/verify/",
            {
                "razorpay_order_id": "order_unknown_999",
                "razorpay_payment_id": "pay_sec_001",
                "razorpay_signature": make_payment_signature("order_unknown_999", "pay_sec_001"),
            },
            format="json",
        )
        self.assertEqual(unknown.status_code, 404)

        # Wrong learner
        self._auth_as("pay_learner2", "StrongPass!239")
        wrong_user = self.client.post(
            "/api/payments/verify/",
            {
                "razorpay_order_id": "order_sec_001",
                "razorpay_payment_id": "pay_sec_001",
                "razorpay_signature": make_payment_signature("order_sec_001", "pay_sec_001"),
            },
            format="json",
        )
        self.assertEqual(wrong_user.status_code, 403)
        self.assertEqual(Enrollment.objects.count(), 0)

    @patch("courses.payment_services.razorpay.Client")
    def test_verify_rejects_mismatched_order_amount_currency_and_uncaptured(self, mock_rz_cls):
        self._create_pending_payment(order_id="order_val_001")
        sig = make_payment_signature("order_val_001", "pay_val_001")
        self._auth_as("pay_learner1", "StrongPass!239")

        # 1. Payment belongs to another order
        mock_rz_cls.return_value = self._mock_client(
            order_id="order_val_001",
            payment_payload={
                "id": "pay_val_001",
                "order_id": "order_OTHER_999",
                "amount": 199800,
                "currency": "INR",
                "status": "captured",
            },
        )
        res_other = self.client.post(
            "/api/payments/verify/",
            {"razorpay_order_id": "order_val_001", "razorpay_payment_id": "pay_val_001", "razorpay_signature": sig},
            format="json",
        )
        self.assertEqual(res_other.status_code, 400)
        self.assertEqual(Enrollment.objects.count(), 0)

        # 2. Wrong amount
        mock_rz_cls.return_value = self._mock_client(
            order_id="order_val_001",
            payment_payload={
                "id": "pay_val_001",
                "order_id": "order_val_001",
                "amount": 100,
                "currency": "INR",
                "status": "captured",
            },
        )
        res_amt = self.client.post(
            "/api/payments/verify/",
            {"razorpay_order_id": "order_val_001", "razorpay_payment_id": "pay_val_001", "razorpay_signature": sig},
            format="json",
        )
        self.assertEqual(res_amt.status_code, 400)
        self.assertEqual(Enrollment.objects.count(), 0)

        # 3. Wrong currency
        mock_rz_cls.return_value = self._mock_client(
            order_id="order_val_001",
            payment_payload={
                "id": "pay_val_001",
                "order_id": "order_val_001",
                "amount": 199800,
                "currency": "USD",
                "status": "captured",
            },
        )
        res_curr = self.client.post(
            "/api/payments/verify/",
            {"razorpay_order_id": "order_val_001", "razorpay_payment_id": "pay_val_001", "razorpay_signature": sig},
            format="json",
        )
        self.assertEqual(res_curr.status_code, 400)
        self.assertEqual(Enrollment.objects.count(), 0)

        # 4. Authorized (uncaptured) payment must not grant enrollment
        mock_rz_cls.return_value = self._mock_client(
            order_id="order_val_001",
            payment_payload={
                "id": "pay_val_001",
                "order_id": "order_val_001",
                "amount": 199800,
                "currency": "INR",
                "status": "authorized",
            },
        )
        res_auth = self.client.post(
            "/api/payments/verify/",
            {"razorpay_order_id": "order_val_001", "razorpay_payment_id": "pay_val_001", "razorpay_signature": sig},
            format="json",
        )
        self.assertEqual(res_auth.status_code, 400)
        self.assertEqual(Enrollment.objects.count(), 0)
        self.assertEqual(Payment.objects.get(razorpay_order_id="order_val_001").status, Payment.Status.AUTHORIZED)

    # ----------------------------------------------------------
    # Webhook Tests
    # ----------------------------------------------------------
    def _post_webhook(self, payload_dict, event_id=None, signature=None):
        raw_body = json.dumps(payload_dict).encode("utf-8")
        sig = signature if signature is not None else make_webhook_signature(raw_body)
        headers = {"HTTP_X_RAZORPAY_SIGNATURE": sig}
        if event_id:
            headers["HTTP_X_RAZORPAY_EVENT_ID"] = event_id
        self.client.credentials()
        return self.client.post(
            "/api/payments/webhook/",
            data=raw_body,
            content_type="application/json",
            **headers,
        )

    def test_webhook_signature_validation_and_lifecycle(self):
        payment = self._create_pending_payment(order_id="order_wh_001")

        captured_payload = {
            "event": "payment.captured",
            "created_at": 1760000100,
            "payload": {
                "payment": {
                    "entity": {
                        "id": "pay_wh_001",
                        "order_id": "order_wh_001",
                        "amount": 199800,
                        "currency": "INR",
                        "status": "captured",
                        "card": {"last4": "1111"},
                        "created_at": 1760000100,
                    }
                }
            },
        }

        # Invalid signature rejected cleanly
        bad_res = self._post_webhook(captured_payload, event_id="evt_bad_1", signature="invalid_wh_sig")
        self.assertEqual(bad_res.status_code, 400)
        self.assertEqual(RazorpayWebhookEvent.objects.count(), 0)
        self.assertEqual(Enrollment.objects.count(), 0)

        # Valid webhook captured -> unlocks enrollment
        ok_res = self._post_webhook(captured_payload, event_id="evt_cap_001")
        self.assertEqual(ok_res.status_code, 200)
        self.assertEqual(ok_res.data["status"], RazorpayWebhookEvent.ProcessingStatus.PROCESSED)
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.CAPTURED)
        self.assertIsNotNone(payment.enrollment_id)
        self.assertEqual(Enrollment.objects.filter(learner=self.learner1, course=self.paid_course).count(), 1)

        # Sensitive raw card sub-object is stripped from stored payload
        stored_evt = RazorpayWebhookEvent.objects.get(event_id="evt_cap_001")
        self.assertNotIn("card", stored_evt.payload["payload"]["payment"]["entity"])

        # Duplicate event ID ignored safely
        dup_evt_res = self._post_webhook(captured_payload, event_id="evt_cap_001")
        self.assertEqual(dup_evt_res.status_code, 200)
        self.assertTrue(dup_evt_res.data["ignored"])
        self.assertEqual(Enrollment.objects.filter(learner=self.learner1, course=self.paid_course).count(), 1)

        # Repeated webhook with NEW event ID does not duplicate enrollment
        repeat_res = self._post_webhook(captured_payload, event_id="evt_cap_002")
        self.assertEqual(repeat_res.status_code, 200)
        self.assertEqual(Enrollment.objects.filter(learner=self.learner1, course=self.paid_course).count(), 1)

        # Out-of-order failed/authorized event must NOT downgrade captured payment
        failed_payload = {
            "event": "payment.failed",
            "payload": {
                "payment": {
                    "entity": {
                        "id": "pay_wh_001",
                        "order_id": "order_wh_001",
                        "amount": 199800,
                        "currency": "INR",
                        "status": "failed",
                        "error_description": "Delayed failure notice",
                    }
                }
            },
        }
        ooo_res = self._post_webhook(failed_payload, event_id="evt_fail_late")
        self.assertEqual(ooo_res.status_code, 200)
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.CAPTURED)

    def test_webhook_failed_event_does_not_create_enrollment(self):
        payment = self._create_pending_payment(order_id="order_fail_001")
        failed_payload = {
            "event": "payment.failed",
            "payload": {
                "payment": {
                    "entity": {
                        "id": "pay_fail_001",
                        "order_id": "order_fail_001",
                        "amount": 199800,
                        "currency": "INR",
                        "status": "failed",
                        "error_description": "Insufficient funds",
                    }
                }
            },
        }
        res = self._post_webhook(failed_payload, event_id="evt_fail_001")
        self.assertEqual(res.status_code, 200)
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.FAILED)
        self.assertEqual(payment.failure_reason, "Insufficient funds")
        self.assertIsNone(payment.enrollment_id)
        self.assertEqual(Enrollment.objects.count(), 0)

    def test_webhook_order_paid_grants_enrollment(self):
        payment = self._create_pending_payment(order_id="order_paid_001")
        order_paid_payload = {
            "event": "order.paid",
            "created_at": 1760000200,
            "payload": {
                "order": {
                    "entity": {
                        "id": "order_paid_001",
                        "amount": 199800,
                        "amount_paid": 199800,
                        "currency": "INR",
                        "status": "paid",
                    }
                },
                "payment": {
                    "entity": {
                        "id": "pay_paid_001",
                        "order_id": "order_paid_001",
                        "amount": 199800,
                        "currency": "INR",
                        "status": "captured",
                        "created_at": 1760000200,
                    }
                },
            },
        }
        res = self._post_webhook(order_paid_payload, event_id="evt_order_paid_001")
        self.assertEqual(res.status_code, 200)
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.CAPTURED)
        self.assertEqual(Enrollment.objects.filter(learner=self.learner1, course=self.paid_course).count(), 1)

    # ----------------------------------------------------------
    # History, Reconciliation & Admin Overview Tests
    # ----------------------------------------------------------
    @patch("courses.payment_services.razorpay.Client")
    def test_payment_history_reconciliation_and_admin_overview(self, mock_rz_cls):
        p1 = self._create_pending_payment(learner=self.learner1, order_id="order_hist_1")
        p2 = Payment.objects.create(
            learner=self.learner2,
            course=self.paid_course,
            razorpay_order_id="order_hist_2",
            razorpay_payment_id="pay_hist_2",
            amount=Decimal("1998.00"),
            currency="INR",
            status=Payment.Status.FAILED,
            failure_reason="Card declined",
        )
        p3 = Payment.objects.create(
            learner=self.learner2,
            course=self.paid_course,
            razorpay_order_id="order_hist_3",
            razorpay_payment_id="pay_hist_3",
            amount=Decimal("1998.00"),
            currency="INR",
            status=Payment.Status.AUTHORIZED,
        )

        # Learner 1 sees only own payments
        self._auth_as("pay_learner1", "StrongPass!239")
        hist = self.client.get("/api/payments/my-payments/")
        self.assertEqual(hist.status_code, 200)
        self.assertEqual(len(hist.data["results"]), 1)
        self.assertEqual(hist.data["results"][0]["razorpay_order_id"], "order_hist_1")
        self.assertEqual(hist.data["results"][0]["display_status"], "Processing")

        # Learner 1 cannot reconcile learner 2's payment
        self.assertEqual(self.client.post(f"/api/payments/{p2.id}/reconcile/").status_code, 403)

        # Learner 1 reconciles p1 after captured at Razorpay -> unlocks enrollment
        mock_rz_cls.return_value = self._mock_client(
            order_id="order_hist_1",
            payment_payload={
                "id": "pay_hist_1",
                "order_id": "order_hist_1",
                "amount": 199800,
                "currency": "INR",
                "status": "captured",
                "created_at": 1760000300,
            },
        )
        rec = self.client.post(f"/api/payments/{p1.id}/reconcile/")
        self.assertEqual(rec.status_code, 200)
        self.assertEqual(rec.data["payment"]["display_status"], "Successful")
        self.assertIsNotNone(rec.data["payment"]["enrollment_id"])

        # Non-admin blocked from admin payment overview
        self.assertEqual(self.client.get("/api/payments/admin/overview/").status_code, 403)
        self._auth_as("pay_inst", "StrongPass!239")
        self.assertEqual(self.client.get("/api/payments/admin/overview/").status_code, 403)

        # Admin sees exact backend-computed stats (captured revenue excludes authorized & failed!)
        self._auth_as("pay_admin", "AdminStrong!239")
        ov = self.client.get("/api/payments/admin/overview/")
        self.assertEqual(ov.status_code, 200)
        self.assertEqual(ov.data["summary"]["total_successful_transactions"], 1)
        self.assertEqual(ov.data["summary"]["total_failed_transactions"], 1)
        self.assertEqual(ov.data["summary"]["total_processing_transactions"], 1)
        self.assertEqual(ov.data["summary"]["total_captured_revenue"], "1998.00")
        self.assertEqual(len(ov.data["recent_transactions"]), 3)
        self.assertEqual(ov.data["course_breakdown"][0]["captured_revenue"], "1998.00")

    # ----------------------------------------------------------
    # Instructor My Students & Earnings Tests
    # ----------------------------------------------------------
    def test_instructor_students_listing_progress_search_and_isolation(self):
        # Other instructor with their own course & enrolled learner
        other_inst = User.objects.create_user(
            username="other_inst",
            email="other_inst@example.com",
            password="StrongPass!239",
            role=User.Role.INSTRUCTOR,
            display_name="Other Instructor",
        )
        other_course = Course.objects.create(
            title="Other Instructor Course",
            short_description="Another instructor's published course.",
            description="Complete course belonging to another instructor only.",
            instructor=other_inst,
            category="Web Development",
            difficulty_level=Course.DifficultyLevel.BEGINNER,
            price=Decimal("999.00"),
            duration="12h",
            status=Course.Status.PUBLISHED,
        )
        Enrollment.objects.create(learner=self.learner2, course=other_course)

        # Build 2 lessons in self.paid_course so progress calculation is non-zero
        sec = CourseSection.objects.create(course=self.paid_course, title="Sec 1", order=1)
        l1 = Lesson.objects.create(
            section=sec,
            title="L1",
            lesson_type=Lesson.LessonType.TEXT,
            content="Content 1",
            order=1,
        )
        l2 = Lesson.objects.create(
            section=sec,
            title="L2",
            lesson_type=Lesson.LessonType.TEXT,
            content="Content 2",
            order=2,
        )

        e1 = Enrollment.objects.create(learner=self.learner1, course=self.paid_course)
        LessonProgress.objects.create(enrollment=e1, lesson=l1, is_completed=True, completed_at=timezone.now())
        e2 = Enrollment.objects.create(
            learner=self.learner2,
            course=self.free_course,
            status=Enrollment.Status.COMPLETED,
            completed_at=timezone.now(),
        )

        # Unauthenticated, learner, and admin rejected
        self.client.credentials()
        self.assertEqual(self.client.get("/api/courses/instructor/students/").status_code, 401)
        self._auth_as("pay_learner1", "StrongPass!239")
        self.assertEqual(self.client.get("/api/courses/instructor/students/").status_code, 403)
        self._auth_as("pay_admin", "AdminStrong!239")
        self.assertEqual(self.client.get("/api/courses/instructor/students/").status_code, 403)

        # Instructor sees only own enrolled students (even if ?instructor_id tampered)
        self._auth_as("pay_inst", "StrongPass!239")
        res = self.client.get(f"/api/courses/instructor/students/?instructor_id={other_inst.id}")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["count"], 2)
        titles = {r["course_title"] for r in res.data["results"]}
        self.assertEqual(titles, {"Paid Full-Stack Django", "Free Python Basics"})
        self.assertNotIn("Other Instructor Course", titles)

        by_course = {r["course_title"]: r for r in res.data["results"]}
        paid_row = by_course["Paid Full-Stack Django"]
        self.assertEqual(paid_row["student_name"], "Pay Learner One")
        self.assertEqual(paid_row["student_email"], "pay_learner1@example.com")
        self.assertEqual(paid_row["progress_percentage"], 50)
        self.assertEqual(paid_row["status"], Enrollment.Status.ACTIVE)

        free_row = by_course["Free Python Basics"]
        self.assertEqual(free_row["student_name"], "Pay Learner Two")
        self.assertEqual(free_row["status"], Enrollment.Status.COMPLETED)

        # Search filter works on name/email/course
        search_res = self.client.get("/api/courses/instructor/students/?search=pay_learner1@example.com")
        self.assertEqual(search_res.status_code, 200)
        self.assertEqual(search_res.data["count"], 1)
        self.assertEqual(search_res.data["results"][0]["course_title"], "Paid Full-Stack Django")

        # Other instructor cannot see pay_inst's students
        self._auth_as("other_inst", "StrongPass!239")
        other_res = self.client.get("/api/courses/instructor/students/")
        self.assertEqual(other_res.status_code, 200)
        self.assertEqual(other_res.data["count"], 1)
        self.assertEqual(other_res.data["results"][0]["course_title"], "Other Instructor Course")

    def test_instructor_earnings_excludes_failed_pending_duplicates_and_respects_snapshot_and_month(self):
        other_inst = User.objects.create_user(
            username="earn_other_inst",
            email="earn_other@example.com",
            password="StrongPass!239",
            role=User.Role.INSTRUCTOR,
            display_name="Other Earn Instructor",
        )
        other_course = Course.objects.create(
            title="Other Paid Course",
            short_description="Belongs to another instructor.",
            description="Revenue from this course must never appear for pay_inst.",
            instructor=other_inst,
            category="Python",
            difficulty_level=Course.DifficultyLevel.BEGINNER,
            price=Decimal("4999.00"),
            duration="15h",
            status=Course.Status.PUBLISHED,
        )
        other_enr = Enrollment.objects.create(learner=self.learner1, course=other_course)
        Payment.objects.create(
            learner=self.learner1,
            course=other_course,
            enrollment=other_enr,
            razorpay_order_id="order_other_cap",
            razorpay_payment_id="pay_other_cap",
            amount=Decimal("4999.00"),
            currency="INR",
            status=Payment.Status.CAPTURED,
            paid_at=timezone.now(),
        )

        # Current month captured payment + enrollment for pay_inst's paid_course
        e1 = Enrollment.objects.create(learner=self.learner1, course=self.paid_course)
        Payment.objects.create(
            learner=self.learner1,
            course=self.paid_course,
            enrollment=e1,
            razorpay_order_id="order_earn_cap_curr",
            razorpay_payment_id="pay_earn_cap_curr",
            amount=Decimal("1998.00"),
            currency="INR",
            status=Payment.Status.CAPTURED,
            paid_at=timezone.now(),
        )

        # Prior-month captured payment snapshot for learner2 on paid_course -> included in all_time, excluded from this_month
        e2 = Enrollment.objects.create(learner=self.learner2, course=self.paid_course)
        now_local = timezone.localtime(timezone.now())
        prev_month_dt = (now_local.replace(day=1, hour=12, minute=0, second=0, microsecond=0) - timedelta(days=5))
        Payment.objects.create(
            learner=self.learner2,
            course=self.paid_course,
            enrollment=e2,
            razorpay_order_id="order_earn_cap_prev",
            razorpay_payment_id="pay_earn_cap_prev",
            amount=Decimal("1499.00"),
            currency="INR",
            status=Payment.Status.CAPTURED,
            paid_at=prev_month_dt,
        )

        # Duplicate failed, created, authorized, and refunded attempts -> MUST ALL be excluded!
        Payment.objects.create(
            learner=self.learner1,
            course=self.paid_course,
            razorpay_order_id="order_earn_failed_retry",
            razorpay_payment_id="pay_earn_failed_retry",
            amount=Decimal("1998.00"),
            currency="INR",
            status=Payment.Status.FAILED,
            failure_reason="Gateway declined",
        )
        Payment.objects.create(
            learner=self.learner2,
            course=self.paid_course,
            razorpay_order_id="order_earn_created_retry",
            amount=Decimal("1998.00"),
            currency="INR",
            status=Payment.Status.CREATED,
        )
        Payment.objects.create(
            learner=self.learner2,
            course=self.paid_course,
            razorpay_order_id="order_earn_auth_retry",
            razorpay_payment_id="pay_earn_auth_retry",
            amount=Decimal("1998.00"),
            currency="INR",
            status=Payment.Status.AUTHORIZED,
        )

        # Update course price later -> must NOT change historical stored Payment.amount snapshot!
        self.paid_course.price = Decimal("2499.00")
        self.paid_course.save(update_fields=["price"])

        # Role checks and URL resolution
        self.assertEqual(reverse("payment_instructor_earnings"), "/api/payments/instructor/earnings/")
        self.assertIs(resolve("/api/payments/instructor/earnings/").func.view_class, InstructorEarningsView)
        self.client.credentials()
        self.assertEqual(self.client.get("/api/payments/instructor/earnings/").status_code, 401)
        self._auth_as("pay_learner1", "StrongPass!239")
        self.assertEqual(self.client.get("/api/payments/instructor/earnings/").status_code, 403)
        self._auth_as("pay_admin", "AdminStrong!239")
        self.assertEqual(self.client.get("/api/payments/instructor/earnings/").status_code, 403)

        # Instructor earnings check (even with ?instructor_id tampered)
        self._auth_as("pay_inst", "StrongPass!239")
        res = self.client.get(f"/api/payments/instructor/earnings/?instructor_id={other_inst.id}")
        self.assertEqual(res.status_code, 200)
        summary = res.data["summary"]
        self.assertEqual(summary["this_month"], "1998.00")
        self.assertEqual(summary["all_time"], "3497.00")  # 1998.00 + 1499.00 snapshot
        self.assertEqual(summary["pending_payout"], "3497.00")
        self.assertEqual(summary["paid_out"], "0.00")
        self.assertFalse(summary["payouts_implemented"])

        breakdown = {row["title"]: row for row in res.data["course_breakdown"]}
        self.assertNotIn("Other Paid Course", breakdown)
        paid_row = breakdown["Paid Full-Stack Django"]
        self.assertEqual(paid_row["successful_enrollments"], 2)
        self.assertEqual(paid_row["captured_payments"], 2)
        self.assertEqual(paid_row["price"], "2499.00")
        self.assertEqual(paid_row["estimated_revenue"], "3497.00")

        # Other instructor sees only their own 4999.00
        self._auth_as("earn_other_inst", "StrongPass!239")
        other_res = self.client.get("/api/payments/instructor/earnings/")
        self.assertEqual(other_res.status_code, 200)
        self.assertEqual(other_res.data["summary"]["all_time"], "4999.00")
        self.assertEqual(len(other_res.data["course_breakdown"]), 1)
        self.assertEqual(other_res.data["course_breakdown"][0]["title"], "Other Paid Course")
