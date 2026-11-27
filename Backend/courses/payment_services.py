from datetime import datetime, timezone as dt_timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import hashlib
import hmac
import json
import uuid

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Count, Sum
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404
from django.utils import timezone
import razorpay
from rest_framework.exceptions import PermissionDenied, ValidationError

from .models import Course, Enrollment, Payment, RazorpayWebhookEvent
from .services import create_verified_enrollment


class RazorpayConfigError(Exception):
    """Raised when Razorpay integration is disabled or missing credentials."""


class PaymentGatewayError(Exception):
    """Raised when Razorpay API communication fails."""


class PaymentVerificationError(Exception):
    """Raised when signature, status, amount, currency, or order verification fails."""


def get_razorpay_config(require_webhook=False):
    enabled = getattr(settings, "RAZORPAY_ENABLED", True)
    if not enabled:
        raise RazorpayConfigError(
            "Razorpay payments are currently disabled (RAZORPAY_ENABLED=False)."
        )

    key_id = (getattr(settings, "RAZORPAY_KEY_ID", "") or "").strip()
    key_secret = (getattr(settings, "RAZORPAY_KEY_SECRET", "") or "").strip()
    webhook_secret = (getattr(settings, "RAZORPAY_WEBHOOK_SECRET", "") or "").strip()
    currency = (getattr(settings, "RAZORPAY_CURRENCY", "INR") or "INR").strip().upper()

    if not key_id or not key_secret:
        raise RazorpayConfigError(
            "Razorpay Test Mode credentials are not configured. "
            "Set RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET in Backend/.env."
        )

    if require_webhook and not webhook_secret:
        raise RazorpayConfigError(
            "Razorpay webhook secret is not configured. "
            "Set RAZORPAY_WEBHOOK_SECRET in Backend/.env."
        )

    return {
        "key_id": key_id,
        "key_secret": key_secret,
        "webhook_secret": webhook_secret,
        "currency": currency,
    }


def get_razorpay_client(cfg=None):
    config = cfg or get_razorpay_config()
    return razorpay.Client(auth=(config["key_id"], config["key_secret"]))


def calculate_amount_paise(amount_decimal):
    try:
        dec = Decimal(amount_decimal)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValidationError({"course_id": "Course price is invalid."}) from exc

    paise_dec = dec * Decimal("100")
    rounded = paise_dec.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    if paise_dec != rounded or rounded <= 0:
        raise ValidationError({"course_id": "Course price must convert cleanly to a positive paise amount."})
    return int(rounded)


def compute_payment_signature(razorpay_order_id, razorpay_payment_id, key_secret):
    payload = f"{razorpay_order_id}|{razorpay_payment_id}".encode("utf-8")
    return hmac.new(key_secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()


def verify_payment_hmac(razorpay_order_id, razorpay_payment_id, razorpay_signature, key_secret):
    if not razorpay_order_id or not razorpay_payment_id or not razorpay_signature:
        return False
    expected = compute_payment_signature(razorpay_order_id, razorpay_payment_id, key_secret)
    return hmac.compare_digest(expected, str(razorpay_signature).strip())


def verify_webhook_hmac(raw_body_bytes, provided_signature, webhook_secret):
    if not raw_body_bytes or not provided_signature or not webhook_secret:
        return False
    expected = hmac.new(
        webhook_secret.encode("utf-8"),
        raw_body_bytes,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, str(provided_signature).strip())


def _parse_razorpay_timestamp(ts_value):
    if ts_value in (None, ""):
        return None
    try:
        return datetime.fromtimestamp(int(ts_value), tz=dt_timezone.utc)
    except (TypeError, ValueError, OSError):
        return None


def create_course_order(learner, course_id):
    cfg = get_razorpay_config()
    course = get_object_or_404(Course.objects.select_related("instructor"), pk=course_id)

    if course.status != Course.Status.PUBLISHED:
        raise ValidationError({"course_id": "Only published courses can be purchased."})

    if Enrollment.objects.filter(learner=learner, course=course).exists():
        raise ValidationError({"course_id": "You are already enrolled in this course."})

    if course.price <= Decimal("0.00"):
        raise ValidationError({"course_id": "Free courses do not require payment. Use free enrollment instead."})

    amount_paise = calculate_amount_paise(course.price)
    receipt = f"srx_c{course.id}_u{learner.id}_{uuid.uuid4().hex[:8]}"[:40]
    client = get_razorpay_client(cfg)

    order_payload = {
        "amount": amount_paise,
        "currency": cfg["currency"],
        "receipt": receipt,
        "notes": {
            "course_id": str(course.id),
            "learner_id": str(learner.id),
        },
    }

    try:
        rz_order = client.order.create(order_payload)
    except Exception as exc:
        raise PaymentGatewayError(
            "Unable to initiate Razorpay order with the payment gateway. Please try again."
        ) from exc

    rz_order_id = (rz_order or {}).get("id")
    if not rz_order_id:
        raise PaymentGatewayError("Payment gateway returned an incomplete order response.")

    payment = Payment.objects.create(
        learner=learner,
        course=course,
        razorpay_order_id=rz_order_id,
        amount=course.price,
        currency=str(rz_order.get("currency") or cfg["currency"]).upper(),
        status=Payment.Status.CREATED,
        receipt=receipt,
    )
    return payment, cfg["key_id"]


@transaction.atomic
def fulfill_captured_payment(payment_id, razorpay_payment_id, paid_at=None):
    payment = (
        Payment.objects.select_for_update(of=("self",))
        .select_related("course", "learner", "enrollment")
        .get(pk=payment_id)
    )

    if payment.status == Payment.Status.REFUNDED:
        raise PaymentVerificationError("Refunded payments cannot be fulfilled for enrollment.")

    if payment.status == Payment.Status.CAPTURED and payment.enrollment_id:
        if payment.razorpay_payment_id and razorpay_payment_id and payment.razorpay_payment_id != razorpay_payment_id:
            raise PaymentVerificationError("Order has already been fulfilled with a different payment reference.")
        return payment, payment.enrollment, False

    if razorpay_payment_id:
        conflicting = (
            Payment.objects.filter(razorpay_payment_id=razorpay_payment_id)
            .exclude(pk=payment.pk)
            .exists()
        )
        if conflicting:
            raise PaymentVerificationError("This Razorpay payment reference is already linked to another order.")

    try:
        enrollment, _ = create_verified_enrollment(payment.learner, payment.course)
    except IntegrityError:
        enrollment = Enrollment.objects.get(learner=payment.learner, course=payment.course)

    payment.status = Payment.Status.CAPTURED
    if razorpay_payment_id:
        payment.razorpay_payment_id = razorpay_payment_id
    payment.enrollment = enrollment
    payment.failure_reason = ""
    payment.paid_at = paid_at or payment.paid_at or timezone.now()
    payment.save(
        update_fields=[
            "status",
            "razorpay_payment_id",
            "enrollment",
            "failure_reason",
            "paid_at",
            "updated_at",
        ]
    )
    return payment, enrollment, True


def _validate_gateway_payment_against_record(payment, rp_payment):
    if not isinstance(rp_payment, dict):
        raise PaymentVerificationError("Payment gateway returned an invalid payment payload.")

    rp_order_id = str(rp_payment.get("order_id") or "").strip()
    if rp_order_id != payment.razorpay_order_id:
        raise PaymentVerificationError("Payment does not belong to the expected Razorpay order.")

    try:
        rp_amount = int(rp_payment.get("amount"))
    except (TypeError, ValueError) as exc:
        raise PaymentVerificationError("Payment gateway returned an invalid payment amount.") from exc

    if rp_amount != payment.amount_paise:
        raise PaymentVerificationError("Payment amount does not match the recorded order amount.")

    rp_currency = str(rp_payment.get("currency") or "").strip().upper()
    if rp_currency != payment.currency.upper():
        raise PaymentVerificationError("Payment currency does not match the recorded order currency.")


@transaction.atomic
def _mark_non_captured_status(payment_id, target_status, razorpay_payment_id=None, failure_reason=""):
    payment = Payment.objects.select_for_update().get(pk=payment_id)
    # Never downgrade an already captured or refunded payment on delayed/out-of-order updates.
    if payment.status in {Payment.Status.CAPTURED, Payment.Status.REFUNDED}:
        return payment

    if payment.status == Payment.Status.FAILED and target_status == Payment.Status.AUTHORIZED:
        return payment

    payment.status = target_status
    if razorpay_payment_id and not (
        Payment.objects.filter(razorpay_payment_id=razorpay_payment_id).exclude(pk=payment.pk).exists()
    ):
        payment.razorpay_payment_id = razorpay_payment_id
    if failure_reason:
        payment.failure_reason = failure_reason[:500]
    payment.save(update_fields=["status", "razorpay_payment_id", "failure_reason", "updated_at"])
    return payment


def verify_and_complete_payment(learner, razorpay_order_id, razorpay_payment_id, razorpay_signature):
    payment = get_object_or_404(
        Payment.objects.select_related("course", "learner", "enrollment"),
        razorpay_order_id=razorpay_order_id,
    )

    if payment.learner_id != learner.id:
        raise PermissionDenied("You do not have permission to verify another learner's payment.")

    cfg = get_razorpay_config()
    if not verify_payment_hmac(
        payment.razorpay_order_id,
        razorpay_payment_id,
        razorpay_signature,
        cfg["key_secret"],
    ):
        raise PaymentVerificationError("Invalid Razorpay payment signature.")

    if payment.status == Payment.Status.CAPTURED and payment.enrollment_id:
        if payment.razorpay_payment_id and payment.razorpay_payment_id != razorpay_payment_id:
            raise PaymentVerificationError("Order has already been fulfilled with a different payment reference.")
        return payment, payment.enrollment

    client = get_razorpay_client(cfg)
    try:
        rp_payment = client.payment.fetch(razorpay_payment_id)
    except Exception as exc:
        raise PaymentGatewayError(
            "Unable to confirm payment status with Razorpay. Please retry or check My Learning shortly."
        ) from exc

    _validate_gateway_payment_against_record(payment, rp_payment)

    rp_status = str(rp_payment.get("status") or "").strip().lower()
    if rp_status == "captured":
        paid_at = _parse_razorpay_timestamp(rp_payment.get("created_at"))
        updated_payment, enrollment, _ = fulfill_captured_payment(
            payment.id,
            razorpay_payment_id,
            paid_at=paid_at,
        )
        return updated_payment, enrollment

    if rp_status == "authorized":
        _mark_non_captured_status(payment.id, Payment.Status.AUTHORIZED, razorpay_payment_id=razorpay_payment_id)
        raise PaymentVerificationError(
            "Payment is authorized but not yet captured. Enrollment will unlock once capture completes."
        )

    if rp_status == "failed":
        reason = rp_payment.get("error_description") or rp_payment.get("error_reason") or "Payment failed at gateway."
        _mark_non_captured_status(
            payment.id,
            Payment.Status.FAILED,
            razorpay_payment_id=razorpay_payment_id,
            failure_reason=reason,
        )
        raise PaymentVerificationError(f"Payment failed: {reason}")

    raise PaymentVerificationError(f"Payment is not captured (current gateway status: {rp_status or 'unknown'}).")


def reconcile_payment_status(learner, payment_id):
    payment = get_object_or_404(
        Payment.objects.select_related("course", "learner", "enrollment"),
        pk=payment_id,
    )
    if payment.learner_id != learner.id:
        raise PermissionDenied("You do not have permission to access another learner's payment.")

    if payment.status == Payment.Status.CAPTURED:
        updated_payment, _, _ = fulfill_captured_payment(
            payment.id,
            payment.razorpay_payment_id,
            paid_at=payment.paid_at,
        )
        return updated_payment

    cfg = get_razorpay_config()
    client = get_razorpay_client(cfg)
    try:
        order_payments_res = client.order.payments(payment.razorpay_order_id)
    except Exception as exc:
        raise PaymentGatewayError("Unable to reconcile payment status with Razorpay.") from exc

    items = []
    if isinstance(order_payments_res, dict):
        items = order_payments_res.get("items") or []
    elif isinstance(order_payments_res, list):
        items = order_payments_res

    captured_item = None
    authorized_item = None
    failed_item = None
    for item in items:
        try:
            _validate_gateway_payment_against_record(payment, item)
        except PaymentVerificationError:
            continue
        st = str(item.get("status") or "").lower()
        if st == "captured":
            captured_item = item
            break
        if st == "authorized" and not authorized_item:
            authorized_item = item
        elif st == "failed" and not failed_item:
            failed_item = item

    if captured_item:
        paid_at = _parse_razorpay_timestamp(captured_item.get("created_at"))
        updated_payment, _, _ = fulfill_captured_payment(
            payment.id,
            captured_item.get("id"),
            paid_at=paid_at,
        )
        return updated_payment

    if authorized_item:
        return _mark_non_captured_status(
            payment.id,
            Payment.Status.AUTHORIZED,
            razorpay_payment_id=authorized_item.get("id"),
        )

    if failed_item:
        reason = failed_item.get("error_description") or failed_item.get("error_reason") or "Payment failed."
        return _mark_non_captured_status(
            payment.id,
            Payment.Status.FAILED,
            razorpay_payment_id=failed_item.get("id"),
            failure_reason=reason,
        )

    return payment


def sanitize_webhook_payload(payload):
    """Strip unneeded sensitive payment instrument details before DB persistence."""
    if not isinstance(payload, dict):
        return {}

    sanitized = {
        "event": payload.get("event"),
        "id": payload.get("id"),
        "account_id": payload.get("account_id"),
        "created_at": payload.get("created_at"),
        "contains": payload.get("contains"),
        "payload": {},
    }
    raw_inner = payload.get("payload") or {}
    if not isinstance(raw_inner, dict):
        return sanitized

    payment_wrap = raw_inner.get("payment")
    if isinstance(payment_wrap, dict) and isinstance(payment_wrap.get("entity"), dict):
        ent = payment_wrap["entity"]
        sanitized["payload"]["payment"] = {
            "entity": {
                "id": ent.get("id"),
                "order_id": ent.get("order_id"),
                "amount": ent.get("amount"),
                "currency": ent.get("currency"),
                "status": ent.get("status"),
                "method": ent.get("method"),
                "captured": ent.get("captured"),
                "error_code": ent.get("error_code"),
                "error_description": ent.get("error_description"),
                "error_reason": ent.get("error_reason"),
                "created_at": ent.get("created_at"),
            }
        }

    order_wrap = raw_inner.get("order")
    if isinstance(order_wrap, dict) and isinstance(order_wrap.get("entity"), dict):
        oent = order_wrap["entity"]
        sanitized["payload"]["order"] = {
            "entity": {
                "id": oent.get("id"),
                "amount": oent.get("amount"),
                "amount_paid": oent.get("amount_paid"),
                "currency": oent.get("currency"),
                "status": oent.get("status"),
                "receipt": oent.get("receipt"),
                "created_at": oent.get("created_at"),
            }
        }
    return sanitized


def _extract_webhook_payment_and_order(payload):
    inner = (payload or {}).get("payload") or {}
    payment_entity = ((inner.get("payment") or {}).get("entity") or {}) if isinstance(inner, dict) else {}
    order_entity = ((inner.get("order") or {}).get("entity") or {}) if isinstance(inner, dict) else {}
    return payment_entity, order_entity


def process_razorpay_webhook(raw_body, provided_signature, header_event_id=None):
    cfg = get_razorpay_config(require_webhook=True)

    if not verify_webhook_hmac(raw_body, provided_signature, cfg["webhook_secret"]):
        raise PaymentVerificationError("Invalid Razorpay webhook signature.")

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValidationError({"payload": "Malformed webhook JSON payload."}) from exc

    if not isinstance(payload, dict):
        raise ValidationError({"payload": "Webhook payload must be a JSON object."})

    event_type = str(payload.get("event") or "").strip()
    if not event_type:
        raise ValidationError({"event": "Webhook event type is required."})

    event_id = (
        str(header_event_id or "").strip()
        or str(payload.get("id") or "").strip()
        or f"sha256_{hashlib.sha256(raw_body).hexdigest()}"
    )

    sanitized_payload = sanitize_webhook_payload(payload)

    webhook_event, created = RazorpayWebhookEvent.objects.get_or_create(
        event_id=event_id,
        defaults={
            "event_type": event_type,
            "payload": sanitized_payload,
            "processing_status": RazorpayWebhookEvent.ProcessingStatus.RECEIVED,
        },
    )
    if not created and webhook_event.processing_status in {
        RazorpayWebhookEvent.ProcessingStatus.PROCESSED,
        RazorpayWebhookEvent.ProcessingStatus.IGNORED,
    }:
        return {
            "status": "duplicate",
            "event_id": webhook_event.event_id,
            "event_type": webhook_event.event_type,
            "ignored": True,
        }

    try:
        with transaction.atomic():
            locked_event = RazorpayWebhookEvent.objects.select_for_update().get(pk=webhook_event.pk)
            if locked_event.processing_status in {
                RazorpayWebhookEvent.ProcessingStatus.PROCESSED,
                RazorpayWebhookEvent.ProcessingStatus.IGNORED,
            }:
                return {
                    "status": "duplicate",
                    "event_id": locked_event.event_id,
                    "event_type": locked_event.event_type,
                    "ignored": True,
                }
            outcome = _apply_webhook_event(event_type, payload)
            locked_event.processing_status = (
                RazorpayWebhookEvent.ProcessingStatus.PROCESSED
                if outcome.get("applied")
                else RazorpayWebhookEvent.ProcessingStatus.IGNORED
            )
            locked_event.processing_error = ""
            locked_event.processed_at = timezone.now()
            locked_event.save(update_fields=["processing_status", "processing_error", "processed_at"])
            return {
                "status": locked_event.processing_status,
                "event_id": locked_event.event_id,
                "event_type": locked_event.event_type,
                "ignored": not outcome.get("applied", False),
                "payment_status": outcome.get("payment_status"),
            }
    except Exception as exc:
        webhook_event.processing_status = RazorpayWebhookEvent.ProcessingStatus.FAILED
        webhook_event.processing_error = str(exc)[:1000]
        webhook_event.processed_at = timezone.now()
        webhook_event.save(update_fields=["processing_status", "processing_error", "processed_at"])
        raise


def _apply_webhook_event(event_type, payload):
    supported = {"payment.authorized", "payment.captured", "payment.failed", "order.paid"}
    if event_type not in supported:
        return {"applied": False, "reason": "Unsupported event type."}

    payment_entity, order_entity = _extract_webhook_payment_and_order(payload)
    rz_order_id = str(payment_entity.get("order_id") or order_entity.get("id") or "").strip()
    rz_payment_id = str(payment_entity.get("id") or "").strip() or None

    if not rz_order_id:
        raise PaymentVerificationError("Webhook event is missing Razorpay order_id.")

    payment = Payment.objects.select_for_update().filter(razorpay_order_id=rz_order_id).first()
    if not payment:
        return {"applied": False, "reason": "No matching local payment record for order."}

    # Never downgrade an already captured or refunded payment from delayed/out-of-order events.
    if payment.status in {Payment.Status.CAPTURED, Payment.Status.REFUNDED}:
        return {"applied": False, "payment_status": payment.status, "reason": "Payment already finalized."}

    # Validate amount & currency against stored local payment record
    entity_with_amount = payment_entity if payment_entity.get("amount") is not None else order_entity
    try:
        webhook_amount = int(entity_with_amount.get("amount"))
    except (TypeError, ValueError) as exc:
        raise PaymentVerificationError("Webhook event is missing a valid amount.") from exc
    if webhook_amount != payment.amount_paise:
        raise PaymentVerificationError("Webhook payment amount does not match local order amount.")

    webhook_currency = str(entity_with_amount.get("currency") or "").strip().upper()
    if webhook_currency != payment.currency.upper():
        raise PaymentVerificationError("Webhook currency does not match local order currency.")

    if event_type == "payment.authorized":
        updated = _mark_non_captured_status(
            payment.id,
            Payment.Status.AUTHORIZED,
            razorpay_payment_id=rz_payment_id,
        )
        return {"applied": True, "payment_status": updated.status}

    if event_type == "payment.failed":
        reason = (
            payment_entity.get("error_description")
            or payment_entity.get("error_reason")
            or "Payment failed webhook received."
        )
        updated = _mark_non_captured_status(
            payment.id,
            Payment.Status.FAILED,
            razorpay_payment_id=rz_payment_id,
            failure_reason=reason,
        )
        return {"applied": True, "payment_status": updated.status}

    if event_type == "payment.captured":
        if payment_entity and str(payment_entity.get("status") or "captured").lower() != "captured":
            return {"applied": False, "payment_status": payment.status}
        paid_at = _parse_razorpay_timestamp(payment_entity.get("created_at") or payload.get("created_at"))
        updated, _, _ = fulfill_captured_payment(payment.id, rz_payment_id, paid_at=paid_at)
        return {"applied": True, "payment_status": updated.status}

    if event_type == "order.paid":
        order_status = str(order_entity.get("status") or "paid").lower()
        payment_status = str(payment_entity.get("status") or "").lower()
        if order_status != "paid" or (payment_entity and payment_status not in {"captured", ""}):
            return {"applied": False, "payment_status": payment.status}
        paid_at = _parse_razorpay_timestamp(
            payment_entity.get("created_at") or order_entity.get("created_at") or payload.get("created_at")
        )
        updated, _, _ = fulfill_captured_payment(payment.id, rz_payment_id, paid_at=paid_at)
        return {"applied": True, "payment_status": updated.status}

    return {"applied": False}


def _fmt_money(val):
    return str(Decimal(val or Decimal("0.00")).quantize(Decimal("0.01")))


def get_instructor_earnings_overview(instructor):
    """Compute verified captured revenue and enrollments strictly for courses owned by instructor."""
    captured_qs = Payment.objects.filter(
        course__instructor=instructor,
        status=Payment.Status.CAPTURED,
    )

    now_local = timezone.localtime(timezone.now())
    month_start = now_local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    all_time_revenue = captured_qs.aggregate(
        total=Coalesce(Sum("amount"), Decimal("0.00"))
    )["total"]

    this_month_revenue = (
        captured_qs.annotate(effective_paid_at=Coalesce("paid_at", "created_at"))
        .filter(effective_paid_at__gte=month_start)
        .aggregate(total=Coalesce(Sum("amount"), Decimal("0.00")))["total"]
    )

    # Payout automation is not implemented yet, so all captured revenue remains pending payout.
    paid_out_revenue = Decimal("0.00")
    pending_payout = max(Decimal("0.00"), all_time_revenue - paid_out_revenue)

    enrollment_counts = dict(
        Enrollment.objects.filter(
            course__instructor=instructor,
            status__in=[Enrollment.Status.ACTIVE, Enrollment.Status.COMPLETED],
        )
        .values("course_id")
        .annotate(cnt=Count("id"))
        .values_list("course_id", "cnt")
    )

    payment_stats_by_course = {}
    for row in (
        captured_qs.values("course_id")
        .annotate(
            rev=Coalesce(Sum("amount"), Decimal("0.00")),
            paid_cnt=Count("id", distinct=True),
        )
    ):
        payment_stats_by_course[row["course_id"]] = row

    instructor_courses = Course.objects.filter(instructor=instructor).order_by("-created_at", "id")
    course_breakdown = []
    for course in instructor_courses:
        pstat = payment_stats_by_course.get(course.id) or {}
        est_revenue = pstat.get("rev") or Decimal("0.00")
        course_breakdown.append(
            {
                "course_id": course.id,
                "title": course.title,
                "status": course.status,
                "status_label": course.get_status_display(),
                "price": _fmt_money(course.price),
                "successful_enrollments": enrollment_counts.get(course.id, 0),
                "captured_payments": pstat.get("paid_cnt", 0),
                "estimated_revenue": _fmt_money(est_revenue),
            }
        )

    course_breakdown.sort(
        key=lambda row: (Decimal(row["estimated_revenue"]), row["successful_enrollments"]),
        reverse=True,
    )

    return {
        "summary": {
            "this_month": _fmt_money(this_month_revenue),
            "all_time": _fmt_money(all_time_revenue),
            "pending_payout": _fmt_money(pending_payout),
            "paid_out": _fmt_money(paid_out_revenue),
            "payouts_implemented": False,
            "payout_status_note": "Not yet paid out — automated instructor payouts are not yet implemented.",
            "currency": "INR",
        },
        "course_breakdown": course_breakdown,
    }
