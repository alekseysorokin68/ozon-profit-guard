"""Alert engine unit tests: rules + 72h anti-spam."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from src.services.alert_engine import (
    ALERT_SPAM_HOURS,
    MARGIN_DROP_PPS,
    AlertContext,
    AlertType,
    avg_margin,
    evaluate_alerts,
    evaluate_margin_drop,
    evaluate_negative_margin,
    filter_allowed,
    is_spam_blocked,
)


def _ctx(**overrides: object) -> AlertContext:
    values: dict[str, object] = {
        "product_id": 1,
        "account_id": 1,
        "units_sold": 8,
        "net_profit": Decimal("-640"),
        "margin_percent": Decimal("-13.3"),
        "missing_cogs": False,
        "min_margin_threshold": Decimal("10.00"),
        "avg_margin_7d": Decimal("20.0"),
    }
    values.update(overrides)
    return AlertContext(**values)  # type: ignore[arg-type]


def test_negative_margin_rule() -> None:
    assert evaluate_negative_margin(_ctx()) is True


def test_negative_margin_requires_units_sold() -> None:
    assert evaluate_negative_margin(_ctx(units_sold=0)) is False


def test_negative_margin_skips_missing_cogs() -> None:
    assert evaluate_negative_margin(_ctx(missing_cogs=True)) is False


def test_negative_margin_skips_positive_profit() -> None:
    assert evaluate_negative_margin(_ctx(net_profit=Decimal("100"))) is False


def test_margin_drop_rule() -> None:
    # margin 5 < threshold 10, avg 20 → drop 15 > 10 p.p.
    ctx = _ctx(
        net_profit=Decimal("100"),
        margin_percent=Decimal("5.0"),
        avg_margin_7d=Decimal("20.0"),
        min_margin_threshold=Decimal("10.00"),
    )
    assert evaluate_margin_drop(ctx) is True


def test_margin_drop_requires_below_threshold() -> None:
    ctx = _ctx(
        net_profit=Decimal("100"),
        margin_percent=Decimal("12.0"),
        avg_margin_7d=Decimal("30.0"),
        min_margin_threshold=Decimal("10.00"),
    )
    assert evaluate_margin_drop(ctx) is False


def test_margin_drop_requires_drop_gt_10pps() -> None:
    # margin 5, avg 14 → drop 9 <= 10 → no alert
    ctx = _ctx(
        net_profit=Decimal("100"),
        margin_percent=Decimal("5.0"),
        avg_margin_7d=Decimal("14.0"),
        min_margin_threshold=Decimal("10.00"),
    )
    assert evaluate_margin_drop(ctx) is False
    # drop exactly 10 → not > 10
    ctx2 = _ctx(
        net_profit=Decimal("100"),
        margin_percent=Decimal("5.0"),
        avg_margin_7d=Decimal("15.0"),
        min_margin_threshold=Decimal("10.00"),
    )
    assert evaluate_margin_drop(ctx2) is False
    # drop 10.0 + epsilon → yes
    ctx3 = _ctx(
        net_profit=Decimal("100"),
        margin_percent=Decimal("5.0"),
        avg_margin_7d=Decimal("15.01"),
        min_margin_threshold=Decimal("10.00"),
    )
    assert evaluate_margin_drop(ctx3) is True
    assert MARGIN_DROP_PPS == Decimal("10.0")


def test_margin_drop_needs_avg_history() -> None:
    ctx = _ctx(avg_margin_7d=None, margin_percent=Decimal("1"), net_profit=Decimal("1"))
    assert evaluate_margin_drop(ctx) is False


def test_evaluate_alerts_can_return_both() -> None:
    ctx = _ctx(
        net_profit=Decimal("-500"),
        margin_percent=Decimal("-5.0"),
        avg_margin_7d=Decimal("25.0"),
        min_margin_threshold=Decimal("10.00"),
        units_sold=5,
        missing_cogs=False,
    )
    types = [d.alert_type for d in evaluate_alerts(ctx)]
    assert types == ["NEGATIVE_MARGIN", "MARGIN_DROP"]


def test_antispam_72h_blocks_recent() -> None:
    now = datetime(2026, 12, 8, 9, 0, tzinfo=UTC)
    sent = now - timedelta(hours=ALERT_SPAM_HOURS - 1)
    assert is_spam_blocked(sent, now) is True


def test_antispam_allows_after_72h() -> None:
    now = datetime(2026, 12, 8, 9, 0, tzinfo=UTC)
    sent = now - timedelta(hours=ALERT_SPAM_HOURS)
    assert is_spam_blocked(sent, now) is False


def test_antispam_allows_when_never_sent() -> None:
    assert is_spam_blocked(None) is False


def test_filter_allowed_respects_antispam() -> None:
    now = datetime(2026, 12, 8, 9, 0, tzinfo=UTC)
    ctx = _ctx()
    decisions = evaluate_alerts(ctx)
    recent: dict[tuple[int, AlertType], datetime] = {
        (1, "NEGATIVE_MARGIN"): now - timedelta(hours=10)
    }
    allowed = filter_allowed(decisions, recent, now)
    types = [d.alert_type for d in allowed]
    assert "NEGATIVE_MARGIN" not in types
    assert "MARGIN_DROP" in types


def test_avg_margin() -> None:
    assert avg_margin([]) is None
    assert avg_margin([Decimal("10"), Decimal("20")]) == Decimal("15")
