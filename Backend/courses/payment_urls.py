from django.urls import path

from .payment_views import (
    AdminPaymentOverviewView,
    CreateRazorpayOrderView,
    InstructorEarningsView,
    MyPaymentsListView,
    PaymentReconcileView,
    RazorpayWebhookView,
    VerifyRazorpayPaymentView,
)

urlpatterns = [
    path("create-order/", CreateRazorpayOrderView.as_view(), name="payment_create_order"),
    path("verify/", VerifyRazorpayPaymentView.as_view(), name="payment_verify"),
    path("webhook/", RazorpayWebhookView.as_view(), name="payment_webhook"),
    path("my-payments/", MyPaymentsListView.as_view(), name="payment_my_list"),
    path("<int:payment_id>/reconcile/", PaymentReconcileView.as_view(), name="payment_reconcile"),
    path("instructor/earnings/", InstructorEarningsView.as_view(), name="payment_instructor_earnings"),
    path("admin/overview/", AdminPaymentOverviewView.as_view(), name="payment_admin_overview"),
]
