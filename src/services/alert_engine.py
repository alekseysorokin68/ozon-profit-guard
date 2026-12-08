"""Alert evaluation (pure) + DB anti-spam helpers.

Rules (AGENT_SPEC §6.5):
- NEGATIVE_MARGIN: net_profit < 0, units_sold > 0, missing_cogs == False
- MARGIN_DROP: margin < product.min_margin_threshold AND drop vs 7-day avg > 10 p.p.
- Anti-spam: same (product_id, alert_type) blocked for 72 hours via sent_alerts
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Literal

AlertType = Literal["NEGATIVE_MARGIN", "MARGIN_DROP"]

ALERT_SPAM_HOURS = 72
MARGIN_DROP_PPS = Decimal("10.0")
ZERO = Decimal("0")


@dataclass(frozen=True, slots=True)
class AlertContext:
    """Inputs for evaluating alerts for one product on one day."""

    product_id: int
    account_id: int
    units_sold: int
    net_profit: Decimal
    margin_percent: Decimal
    missing_cogs: bool
    min_margin_threshold: Decimal
    avg_margin_7d: Decimal | None


@dataclass(frozen=True, slots=True)
class AlertDecision:
    product_id: int
    account_id: int
    alert_type: AlertType
    reason: str


def evaluate_negative_margin(ctx: AlertContext) -> bool:
    return ctx.net_profit < ZERO and ctx.units_sold > 0 and not ctx.missing_cogs


def evaluate_margin_drop(ctx: AlertContext) -> bool:
    if ctx.avg_margin_7d is None:
        return False
    if ctx.missing_cogs:
        return False
    if ctx.units_sold <= 0:
        return False
    if ctx.margin_percent >= ctx.min_margin_threshold:
        return False
    drop = ctx.avg_margin_7d - ctx.margin_percent
    return drop > MARGIN_DROP_PPS


def evaluate_alerts(ctx: AlertContext) -> list[AlertDecision]:
    """Return applicable alert types for a product (order stable)."""
    decisions: list[AlertDecision] = []
    if evaluate_negative_margin(ctx):
        decisions.append(
            AlertDecision(
                product_id=ctx.product_id,
                account_id=ctx.account_id,
                alert_type="NEGATIVE_MARGIN",
                reason="net_profit<0 with sales and known COGS",
            )
        )
    if evaluate_margin_drop(ctx):
        decisions.append(
            AlertDecision(
                product_id=ctx.product_id,
                account_id=ctx.account_id,
                alert_type="MARGIN_DROP",
                reason=(
                    f"margin {ctx.margin_percent} < threshold "
                    f"{ctx.min_margin_threshold} and drop vs 7d avg "
                    f"{ctx.avg_margin_7d} > {MARGIN_DROP_PPS} p.p."
                ),
            )
        )
    return decisions


def is_spam_blocked(
    recent_sent_at: datetime | None,
    now: datetime | None = None,
    *,
    hours: int = ALERT_SPAM_HOURS,
) -> bool:
    """True if an alert of this type was already sent within the window."""
    if recent_sent_at is None:
        return False
    current = now or datetime.now(UTC)
    sent = recent_sent_at if recent_sent_at.tzinfo else recent_sent_at.replace(tzinfo=UTC)
    current = current if current.tzinfo else current.replace(tzinfo=UTC)
    return current - sent < timedelta(hours=hours)


def filter_allowed(
    decisions: Iterable[AlertDecision],
    recent_by_key: dict[tuple[int, AlertType], datetime],
    now: datetime | None = None,
) -> list[AlertDecision]:
    """Drop decisions blocked by 72h anti-spam on (product_id, alert_type)."""
    allowed: list[AlertDecision] = []
    for decision in decisions:
        key = (decision.product_id, decision.alert_type)
        sent_at = recent_by_key.get(key)
        if is_spam_blocked(sent_at, now):
            continue
        allowed.append(decision)
    return allowed


def avg_margin(values: Iterable[Decimal]) -> Decimal | None:
    """Arithmetic mean of prior margins; None when empty."""
    items = list(values)
    if not items:
        return None
    total = sum(items, ZERO)
    return total / Decimal(len(items))
