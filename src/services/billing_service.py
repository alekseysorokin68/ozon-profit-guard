"""Billing domain: plans, subscription extension, expiry notifications.

Pure date math is unit-testable without DB/network.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Literal

PlanId = Literal["basic", "annual"]

TRIAL_DAYS = 7
NOTICE_HOURS_BEFORE = 24

# Locked prices from AGENT_SPEC §6.7
PLAN_DAYS: dict[PlanId, int] = {"basic": 30, "annual": 365}
PLAN_AMOUNT: dict[PlanId, Decimal] = {
    "basic": Decimal("1490.00"),
    "annual": Decimal("11900.00"),
}
PLAN_LABEL: dict[PlanId, str] = {
    "basic": "Базовый 30 дней — 1 490 ₽",
    "annual": "Годовой 365 дней — 11 900 ₽",
}


@dataclass(frozen=True, slots=True)
class SubscriptionState:
    trial_until: datetime | None
    subscription_until: datetime | None


def is_active(state: SubscriptionState, now: datetime | None = None) -> bool:
    current = now or datetime.now(UTC)
    if state.subscription_until is not None and state.subscription_until > current:
        return True
    if state.trial_until is not None and state.trial_until > current:
        return True
    return False


def extension_base_date(
    subscription_until: datetime | None,
    trial_until: datetime | None,
) -> datetime | None:
    """Base for paid extension: max(active paid end, trial end) — keeps trial remainder."""
    ends = [d for d in (subscription_until, trial_until) if d is not None]
    if not ends:
        return None
    return max(ends)


def extend_subscription(
    current_end: datetime | None,
    plan_days: int,
    *,
    now: datetime | None = None,
) -> datetime:
    """Add plan_days to current_end if active, else to now (AGENT_SPEC §6.7)."""
    current = now or datetime.now(UTC)
    if current_end is not None and current_end > current:
        base = current_end
    else:
        base = current
    # Normalize to UTC if naive
    if base.tzinfo is None:
        base = base.replace(tzinfo=UTC)
    return base + timedelta(days=plan_days)


def format_subscription_until(value: datetime) -> str:
    local = value if value.tzinfo else value.replace(tzinfo=UTC)
    return local.strftime("%d.%m.%Y")


def payment_success_message(subscription_until: datetime) -> str:
    return (
        f"✅ Оплата получена! Подписка активна до {format_subscription_until(subscription_until)}"
    )


def expiry_notice_kind(
    state: SubscriptionState,
    now: datetime | None = None,
) -> Literal["none", "expiring_24h", "expired"]:
    """Classify expiry notice for scheduler: none | expiring_24h | expired."""
    current = now or datetime.now(UTC)
    ends = [d for d in (state.subscription_until, state.trial_until) if d is not None]
    if not ends:
        return "none"
    # Effective end = max of still-relevant ends (subscription preferred if later)
    effective = max(ends)
    if effective.tzinfo is None:
        effective = effective.replace(tzinfo=UTC)

    if effective <= current:
        # Only report expired if the *latest* of both is past
        if all((d.replace(tzinfo=UTC) if d.tzinfo is None else d) <= current for d in ends):
            return "expired"
        return "none"

    hours_left = (effective - current).total_seconds() / 3600.0
    if 0 < hours_left <= NOTICE_HOURS_BEFORE:
        return "expiring_24h"
    return "none"


def expiry_notice_text(kind: Literal["expiring_24h", "expired"]) -> str:
    if kind == "expiring_24h":
        return (
            "⏳ Подписка истекает в течение 24 часов.\n"
            "Продлите доступ, чтобы не потерять синхронизацию и дайджесты.\n"
            "Команда: /subscription"
        )
    return (
        "🚫 Срок подписки и триала истёк.\n"
        "Синхронизация и дайджесты приостановлены.\n"
        "Продлите доступ: /subscription\n"
        "Доступны: /start, /demo, /subscription, отчёт и удаление магазинов."
    )
