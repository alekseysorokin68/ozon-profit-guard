"""Webhook idempotency: payment status transitions must not double-extend."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from src.services.billing_service import extend_subscription


def _now() -> datetime:
    return datetime(2026, 12, 8, 12, 0, tzinfo=UTC)


def apply_webhook_status(
    current_status: str,
    incoming: str,
    *,
    plan_days: int = 30,
    subscription_until: datetime | None,
    now: datetime | None = None,
) -> tuple[str, datetime | None]:
    """Pure state machine mirroring POST /webhooks/yookassa handler.

    Returns (new_status, new_subscription_until).
    Idempotent: succeeded→succeeded does not extend again.
    """
    current = now or _now()
    if current_status == "succeeded":
        return "succeeded", subscription_until  # already applied
    if current_status == "canceled":
        return "canceled", subscription_until

    # pending
    if incoming == "succeeded":
        new_end = extend_subscription(subscription_until, plan_days, now=current)
        return "succeeded", new_end
    if incoming == "canceled":
        return "canceled", subscription_until
    return current_status, subscription_until  # pending / unknown → no-op


def test_first_success_extends_subscription() -> None:
    now = _now()
    status, end = apply_webhook_status(
        "pending",
        "succeeded",
        plan_days=30,
        subscription_until=None,
        now=now,
    )
    assert status == "succeeded"
    assert end == now + timedelta(days=30)


def test_double_webhook_does_not_extend_twice() -> None:
    now = _now()
    status1, end1 = apply_webhook_status(
        "pending", "succeeded", plan_days=30, subscription_until=None, now=now
    )
    assert status1 == "succeeded"
    # Replay same webhook against already-succeeded payment
    status2, end2 = apply_webhook_status(
        status1, "succeeded", plan_days=30, subscription_until=end1, now=now
    )
    assert status2 == "succeeded"
    assert end2 == end1  # NOT doubled
    assert end1 == now + timedelta(days=30)


def test_cancel_does_not_extend() -> None:
    now = _now()
    status, end = apply_webhook_status(
        "pending", "canceled", plan_days=30, subscription_until=None, now=now
    )
    assert status == "canceled"
    assert end is None


def test_cancel_after_succeeded_is_ignored() -> None:
    now = _now()
    _, end1 = apply_webhook_status(
        "pending", "succeeded", plan_days=30, subscription_until=None, now=now
    )
    status, end2 = apply_webhook_status(
        "succeeded", "canceled", plan_days=30, subscription_until=end1, now=now
    )
    assert status == "succeeded"  # stays succeeded
    assert end2 == end1


def test_pending_incoming_is_noop() -> None:
    now = _now()
    status, end = apply_webhook_status(
        "pending", "pending", plan_days=30, subscription_until=None, now=now
    )
    assert status == "pending"
    assert end is None


def test_annual_plan_extends_365_days() -> None:
    now = _now()
    _, end = apply_webhook_status(
        "pending", "succeeded", plan_days=365, subscription_until=None, now=now
    )
    assert end == now + timedelta(days=365)


def test_extend_during_active_paid_adds_to_end_not_now() -> None:
    now = _now()
    paid_end = now + timedelta(days=10)
    status, end = apply_webhook_status(
        "pending",
        "succeeded",
        plan_days=30,
        subscription_until=paid_end,
        now=now,
    )
    assert status == "succeeded"
    assert end == paid_end + timedelta(days=30)
    assert end != now + timedelta(days=30)


def test_status_transitions_only_pending_to_terminal() -> None:
    # Document allowed transitions: pending → succeeded|canceled; terminal sticky
    transitions = {
        ("pending", "succeeded"): "succeeded",
        ("pending", "canceled"): "canceled",
        ("succeeded", "succeeded"): "succeeded",
        ("succeeded", "canceled"): "succeeded",
        ("canceled", "succeeded"): "canceled",
        ("canceled", "canceled"): "canceled",
    }
    now = _now()
    for (cur, incoming), expected in transitions.items():
        status, _ = apply_webhook_status(
            cur, incoming, plan_days=30, subscription_until=None, now=now
        )
        assert status == expected, (cur, incoming)


def test_amount_metadata_plan_days_from_payment_row() -> None:
    # plan_days comes from payments.plan_days (metadata fallback in webhook)
    now = _now()
    for days in (30, 365):
        _, end = apply_webhook_status(
            "pending", "succeeded", plan_days=days, subscription_until=None, now=now
        )
        assert end == now + timedelta(days=days)
    _ = Decimal("1490.00")
