from datetime import date
from decimal import Decimal

from src.services.demo_service import DEMO_STORE_NAME, get_demo_alert, get_demo_rows
from src.services.digest_service import (
    DEMO_TAG,
    format_demo_alert,
    format_demo_digest,
)


def test_demo_dataset_has_five_products() -> None:
    rows = get_demo_rows()
    assert len(rows) == 5


def test_demo_dataset_shape() -> None:
    rows = get_demo_rows()
    high = [r for r in rows if r.net_profit > 0 and r.margin_percent >= Decimal("15")]
    ad_squeezed = [r for r in rows if 0 < r.margin_percent < Decimal("10")]
    negative = [r for r in rows if r.net_profit < 0]
    assert len(high) >= 3
    assert len(ad_squeezed) >= 1
    assert len(negative) >= 1
    assert negative[0].units_returned > 0


def test_demo_rows_are_decimal_typed() -> None:
    for row in get_demo_rows():
        assert isinstance(row.gross_revenue, Decimal)
        assert isinstance(row.net_profit, Decimal)
        assert isinstance(row.margin_percent, Decimal)


def test_demo_alert_shape() -> None:
    alert = get_demo_alert()
    assert alert["type"] == "NEGATIVE_MARGIN"
    assert alert["store"] == DEMO_STORE_NAME
    assert alert["offer_id"]


def test_format_demo_digest_contains_required_markers() -> None:
    text = format_demo_digest(date(2026, 12, 7))
    assert DEMO_TAG in text
    assert DEMO_STORE_NAME in text
    assert "📊 Сводка за вчера" in text
    assert "07.12.2026" in text
    assert "🏆 Топ-3 по прибыли:" in text
    assert "💰 Выручка:" in text
    assert "✅ Чистая прибыль:" in text


def test_format_demo_alert_contains_required_markers() -> None:
    text = format_demo_alert()
    assert DEMO_TAG in text
    assert "🚨 УБЫТОЧНАЯ ПРОДАЖА" in text
    assert DEMO_STORE_NAME in text
    assert "Чехол силиконовый" in text
