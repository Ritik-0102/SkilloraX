from decimal import Decimal

from django.db.models import Count, Q, Sum
from django.db.models.functions import Coalesce
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Course, Payment
from .payment_services import (
    PaymentGatewayError,
    PaymentVerificationError,
    RazorpayConfigError,
    create_course_order,
    get_instructor_earnings_overview,
    process_razorpay_webhook,
    reconcile_payment_status,
    verify_and_complete_payment,
)
from .permissions import IsAdminRole, IsInstructor, IsLearner
from .serializers import (
    AdminPaymentTransactionSerializer,
    EnrollmentSerializer,
    PaymentHistorySerializer,
    PaymentOrderCreateSerializer,
    PaymentVerifySerializer,
)


class CreateRazorpayOrderView(APIView):
    permission_classes = [IsAuthenticated, IsLearner]

    def post(self, request):
        serializer = PaymentOrderCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        course_id = serializer.validated_data["course_id"]

        try:
            payment, key_id = create_course_order(request.user, course_id)
        except RazorpayConfigError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        except PaymentGatewayError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)

        return Response(
            {
                "payment_id": payment.id,
                "razorpay_order_id": payment.razorpay_order_id,
                "razorpay_key_id": key_id,
                "amount": payment.amount_paise,
                "amount_inr": str(payment.amount),
                "currency": payment.currency,
                "course": {
                    "id": payment.course_id,
                    "title": payment.course.title,
                },
            },
            status=status.HTTP_201_CREATED,
        )


class VerifyRazorpayPaymentView(APIView):
    permission_classes = [IsAuthenticated, IsLearner]

    def post(self, request):
        serializer = PaymentVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            payment, enrollment = verify_and_complete_payment(
                learner=request.user,
                razorpay_order_id=serializer.validated_data["razorpay_order_id"],
                razorpay_payment_id=serializer.validated_data["razorpay_payment_id"],
                razorpay_signature=serializer.validated_data["razorpay_signature"],
            )
        except RazorpayConfigError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        except PaymentGatewayError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)
        except PaymentVerificationError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            {
                "message": "Payment verified and course enrollment activated.",
                "payment": PaymentHistorySerializer(payment).data,
                "enrollment": EnrollmentSerializer(enrollment).data,
            },
            status=status.HTTP_200_OK,
        )


@method_decorator(csrf_exempt, name="dispatch")
class RazorpayWebhookView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        raw_body = request.body
        signature = request.META.get("HTTP_X_RAZORPAY_SIGNATURE", "")
        event_id = request.META.get("HTTP_X_RAZORPAY_EVENT_ID", "")

        try:
            result = process_razorpay_webhook(raw_body, signature, header_event_id=event_id)
        except RazorpayConfigError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        except PaymentVerificationError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(result, status=status.HTTP_200_OK)


class MyPaymentsListView(APIView):
    permission_classes = [IsAuthenticated, IsLearner]

    def get(self, request):
        payments = (
            Payment.objects.select_related("course", "enrollment")
            .filter(learner=request.user)
            .order_by("-created_at")
        )
        return Response({"results": PaymentHistorySerializer(payments, many=True).data})


class PaymentReconcileView(APIView):
    permission_classes = [IsAuthenticated, IsLearner]

    def post(self, request, payment_id):
        try:
            payment = reconcile_payment_status(request.user, payment_id)
        except RazorpayConfigError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        except PaymentGatewayError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)
        except PaymentVerificationError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            {
                "message": "Payment status checked.",
                "payment": PaymentHistorySerializer(payment).data,
            },
            status=status.HTTP_200_OK,
        )


class AdminPaymentOverviewView(APIView):
    permission_classes = [IsAuthenticated, IsAdminRole]

    def get(self, request):
        summary = Payment.objects.aggregate(
            total_successful_transactions=Count("id", filter=Q(status=Payment.Status.CAPTURED)),
            total_failed_transactions=Count("id", filter=Q(status=Payment.Status.FAILED)),
            total_processing_transactions=Count(
                "id",
                filter=Q(status__in=[Payment.Status.CREATED, Payment.Status.AUTHORIZED]),
            ),
            total_captured_revenue=Coalesce(
                Sum("amount", filter=Q(status=Payment.Status.CAPTURED)),
                Decimal("0.00"),
            ),
        )

        recent_payments = (
            Payment.objects.select_related("learner", "course", "enrollment")
            .order_by("-created_at")[:25]
        )

        course_rows = (
            Course.objects.filter(Q(payments__isnull=False) | Q(price__gt=Decimal("0.00")))
            .distinct()
            .annotate(
                successful_count=Count("payments", filter=Q(payments__status=Payment.Status.CAPTURED)),
                failed_count=Count("payments", filter=Q(payments__status=Payment.Status.FAILED)),
                processing_count=Count(
                    "payments",
                    filter=Q(payments__status__in=[Payment.Status.CREATED, Payment.Status.AUTHORIZED]),
                ),
                captured_revenue=Coalesce(
                    Sum("payments__amount", filter=Q(payments__status=Payment.Status.CAPTURED)),
                    Decimal("0.00"),
                ),
            )
            .order_by("-captured_revenue", "-successful_count", "title")
        )

        course_breakdown = [
            {
                "course_id": c.id,
                "title": c.title,
                "price": str(Decimal(c.price or Decimal("0.00")).quantize(Decimal("0.01"))),
                "status": c.status,
                "successful_transactions": c.successful_count,
                "failed_transactions": c.failed_count,
                "processing_transactions": c.processing_count,
                "captured_revenue": str(Decimal(c.captured_revenue or Decimal("0.00")).quantize(Decimal("0.01"))),
            }
            for c in course_rows
        ]

        return Response(
            {
                "summary": {
                    "total_successful_transactions": summary["total_successful_transactions"] or 0,
                    "total_failed_transactions": summary["total_failed_transactions"] or 0,
                    "total_processing_transactions": summary["total_processing_transactions"] or 0,
                    "total_captured_revenue": str(
                        Decimal(summary["total_captured_revenue"] or Decimal("0.00")).quantize(Decimal("0.01"))
                    ),
                    "currency": "INR",
                },
                "course_breakdown": course_breakdown,
                "recent_transactions": AdminPaymentTransactionSerializer(recent_payments, many=True).data,
            }
        )


class InstructorEarningsView(APIView):
    permission_classes = [IsAuthenticated, IsInstructor]

    def get(self, request):
        return Response(get_instructor_earnings_overview(request.user))
