"""Billing service unit tests: extend math, active state, expiry notices."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from src.services.billing_service import (
    PLAN_AMOUNT,
    PLAN_DAYS,
    SubscriptionState,
    expiry_notice_kind,
    expiry_notice_text,
    extend_subscription,
    extension_base_date,
    format_subscription_until,
    is_active,
    payment_success_message,
)


def test_extend_during_active_trial_adds_to_trial_end() -> None:
    now = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
    trial_end = now + timedelta(days=3)  # trial still active
    result = extend_subscription(trial_end, 30, now=now)
    # Spec: if trial/subscription still active → add to current end
    # Here current_end param is trial_end which is active → +30 from trial_end
    assert result == trial_end + timedelta(days=30)


def test_extend_after_expiry_adds_to_now() -> None:
    now = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
    expired = now - timedelta(days=5)
    result = extend_subscription(expired, 30, now=now)
    assert result == now + timedelta(days=30)


def test_extend_no_current_end_adds_to_now() -> None:
    now = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
    result = extend_subscription(None, 365, now=now)
    assert result == now + timedelta(days=365)


def test_extend_from_paid_subscription_end() -> None:
    now = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
    paid_end = now + timedelta(days=10)
    result = extend_subscription(paid_end, 30, now=now)
    assert result == paid_end + timedelta(days=30)


def test_is_active_trial_only() -> None:
    now = datetime(2026, 12, 8, tzinfo=UTC)
    state = SubscriptionState(trial_until=now + timedelta(days=1), subscription_until=None)
    assert is_active(state, now) is True


def test_is_active_expired_both() -> None:
    now = datetime(2026, 12, 8, tzinfo=UTC)
    state = SubscriptionState(
        trial_until=now - timedelta(hours=1),
        subscription_until=now - timedelta(days=1),
    )
    assert is_active(state, now) is False


def test_is_active_paid_wins_over_expired_trial() -> None:
    now = datetime(2026, 12, 8, tzinfo=UTC)
    state = SubscriptionState(
        trial_until=now - timedelta(days=10),
        subscription_until=now + timedelta(days=5),
    )
    assert is_active(state, now) is True


def test_plan_prices_and_days() -> None:
    assert PLAN_DAYS["basic"] == 30
    assert PLAN_DAYS["annual"] == 365
    assert PLAN_AMOUNT["basic"] == Decimal("1490.00")
    assert PLAN_AMOUNT["annual"] == Decimal("11900.00")


def test_format_and_success_message() -> None:
    until = datetime(2027, 1, 15, tzinfo=UTC)
    assert format_subscription_until(until) == "15.01.2027"
    msg = payment_success_message(until)
    assert "✅ Оплата получена!" in msg
    assert "15.01.2027" in msg


def test_expiry_notice_expiring_24h() -> None:
    now = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
    state = SubscriptionState(
        trial_until=now - timedelta(days=1),
        subscription_until=now + timedelta(hours=12),
    )
    assert expiry_notice_kind(state, now) == "expiring_24h"


def test_expiry_notice_expired() -> None:
    now = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
    state = SubscriptionState(
        trial_until=now - timedelta(hours=2),
        subscription_until=now - timedelta(hours=2),
    )
    assert expiry_notice_kind(state, now) == "expired"


def test_expiry_notice_none_when_healthy() -> None:
    now = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
    state = SubscriptionState(
        trial_until=now - timedelta(days=1),
        subscription_until=now + timedelta(days=30),
    )
    assert expiry_notice_kind(state, now) == "none"


def test_expiry_notice_text_mentions_subscription_command() -> None:
    assert "/subscription" in expiry_notice_text("expiring_24h")
    assert "/subscription" in expiry_notice_text("expired")


def test_extension_base_date_prefers_later_trial_or_paid() -> None:
    now = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
    trial = now + timedelta(days=3)
    paid = now + timedelta(days=10)
    assert extension_base_date(None, trial) == trial
    assert extension_base_date(paid, trial) == paid  # paid later wins
    assert extension_base_date(paid, None) == paid
    assert extension_base_date(None, None) is None
    # Trial later than expired paid → trial wins
    expired_paid = now - timedelta(days=1)
    assert extension_base_date(expired_paid, trial) == trial


def test_extend_keeps_trial_remainder_when_paid_is_none() -> None:
    """Webhook: max(subscription_until, trial_until) then + plan_days."""
    now = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
    trial_end = now + timedelta(days=3)  # 3 days left on trial
    base = extension_base_date(None, trial_end)
    result = extend_subscription(base, 30, now=now)
    # Paid period stacks on trial end → total 33 days from now
    assert result == trial_end + timedelta(days=30)
    assert result == now + timedelta(days=33)


def test_extend_keeps_trial_remainder_when_paid_expired() -> None:
    now = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
    trial_end = now + timedelta(days=5)
    expired_paid = now - timedelta(days=2)
    base = extension_base_date(expired_paid, trial_end)
    result = extend_subscription(base, 30, now=now)
    assert result == trial_end + timedelta(days=30)
    # Not now+30 (which would ignore trial remainder)
    assert result != now + timedelta(days=30)


def test_extend_webhook_style_max_of_both_ends() -> None:
    """Mirrors webhooks.py: extension_base_date then extend_subscription."""
    now = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
    trial_end = now + timedelta(days=2)
    paid_end = now + timedelta(days=40)
    base = extension_base_date(paid_end, trial_end)
    result = extend_subscription(base, 30, now=now)
    assert result == paid_end + timedelta(days=30)
    assert result == now + timedelta(days=70)
