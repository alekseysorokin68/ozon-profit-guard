"""Golden-string tests for digest §6.4 and alert §6.5 formatters."""

from datetime import date
from decimal import Decimal

from src.services.digest_service import (
    DigestTotals,
    MarginDropPayload,
    NegativeAlertPayload,
    format_digest,
    format_margin_drop_alert,
    format_negative_alert,
)


def _sample_totals() -> DigestTotals:
    return DigestTotals(
        day=date(2026, 12, 7),
        store_name="ИП Иванов",
        revenue=Decimal("148500"),
        units=64,
        commission=Decimal("26730"),
        logistics=Decimal("21400"),
        ad=Decimal("9500"),
        acquiring_other=Decimal("3570"),
        cogs=Decimal("44800"),
        tax=Decimal("8910"),
        tax_rate=Decimal("6"),
        net_profit=Decimal("33590"),
        missing_cogs_count=4,
        top_products=(
            ("Термос стальной 1л", Decimal("12400"), Decimal("28")),
            ("Набор контейнеров", Decimal("8150"), Decimal("24")),
            ("Кружка дорожная", Decimal("5200"), Decimal("19")),
        ),
    )


def test_digest_golden_structure() -> None:
    text = format_digest(_sample_totals())
    lines = text.split("\n")

    assert lines[0] == "📊 Сводка за вчера (07.12.2026)"
    assert lines[1] == "🏪 Магазин: ИП Иванов"
    assert lines[2] == ""
    assert lines[3] == "💰 Выручка: 148 500 ₽ (64 шт.)"
    # fees total = 26730+21400+9500+3570 = 61200; pct = 61200/148500*100 ≈ 41.2%
    assert lines[4] == "📦 Удержания Ozon: −61 200 ₽ (41.2%)"
    assert lines[5] == "  • Комиссия: −26 730 ₽"
    assert lines[6] == "  • Логистика и последняя миля: −21 400 ₽"
    assert lines[7] == "  • Реклама и продвижение: −9 500 ₽"
    assert lines[8] == "  • Эквайринг и прочее: −3 570 ₽"
    assert lines[9] == "🏭 Себестоимость (COGS): −44 800 ₽"
    assert lines[10] == "🧾 Налог (6%): −8 910 ₽"
    assert lines[11] == "────────────────────────"
    assert lines[12] == "✅ Чистая прибыль: +33 590 ₽ (Маржа: 22.6%)"
    assert lines[13] == ""
    assert lines[14] == "🏆 Топ-3 по прибыли:"
    assert lines[15] == "1. Термос стальной 1л — +12 400 ₽ (28.0%)"
    assert lines[16] == "2. Набор контейнеров — +8 150 ₽ (24.0%)"
    assert lines[17] == "3. Кружка дорожная — +5 200 ₽ (19.0%)"
    assert lines[18] == ""
    assert "⚠️ Внимание: у 4 проданных товаров" in text
    assert "Пришлите файл /excel." in text


def test_digest_without_missing_cogs_omits_warning() -> None:
    totals = _sample_totals()
    clean = DigestTotals(
        day=totals.day,
        store_name=totals.store_name,
        revenue=totals.revenue,
        units=totals.units,
        commission=totals.commission,
        logistics=totals.logistics,
        ad=totals.ad,
        acquiring_other=totals.acquiring_other,
        cogs=totals.cogs,
        tax=totals.tax,
        tax_rate=totals.tax_rate,
        net_profit=totals.net_profit,
        missing_cogs_count=0,
        top_products=totals.top_products,
    )
    text = format_digest(clean)
    assert "⚠️ Внимание" not in text


def test_alert_golden_negative_margin() -> None:
    payload = NegativeAlertPayload(
        store_name="ИП Иванов",
        product_name="Чехол силиконовый",
        offer_id="CH-012",
        units_sold=8,
        revenue=Decimal("4800"),
        net_profit=Decimal("-640"),
        margin_percent=Decimal("-13.3"),
        units_returned=3,
    )
    text = format_negative_alert(payload)
    lines = text.split("\n")
    assert lines[0] == "🚨 УБЫТОЧНАЯ ПРОДАЖА"
    assert lines[1] == "🏪 Магазин: ИП Иванов"
    assert lines[2] == "📦 Товар: Чехол силиконовый (Арт: CH-012)"
    assert lines[3] == ""
    assert lines[4] == "Продано за вчера: 8 шт. на сумму 4 800 ₽"
    # per_unit = -640/8 = -80
    assert lines[5] == "Чистый убыток: -640 ₽ (-80 ₽/шт., маржа -13.3%)"
    assert lines[6] == (
        "Вероятная причина: обратная логистика (возвраты: 3 шт.) и рост расходов на рекламу."
    )


def test_margin_drop_alert_format() -> None:
    payload = MarginDropPayload(
        store_name="ИП Иванов",
        product_name="Термос",
        offer_id="T-1",
        margin_percent=Decimal("4.0"),
        avg_margin_7d=Decimal("22.5"),
        min_margin_threshold=Decimal("10.0"),
    )
    text = format_margin_drop_alert(payload)
    assert text.startswith("📉 ПАДЕНИЕ МАРЖИ")
    assert "🏪 Магазин: ИП Иванов" in text
    assert "Маржа вчера: 4.0%" in text
    assert "Средняя за 7 дней: 22.5%" in text
    assert "падение 18.5 п.п." in text


def test_digest_tax_rate_formats_without_trailing_zero() -> None:
    totals = _sample_totals()
    # tax_rate 6.00 → "6%"
    assert "🧾 Налог (6%):" in format_digest(totals)


def test_digest_percent_one_decimal_place() -> None:
    text = format_digest(_sample_totals())
    assert "(Маржа: 22.6%)" in text
    assert "41.2%" in text
