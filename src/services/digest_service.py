"""Digest / alert text formatting.

Phase 1: demo formatter only. Phase 4 adds format_digest() / format_alert()
matching AGENT_SPEC.md §6.4 / §6.5 verbatim.
"""

from datetime import date
from decimal import Decimal

from src.services.demo_service import DEMO_STORE_NAME, DemoSkuRow, get_demo_alert, get_demo_rows

DEMO_TAG = "[ДЕМО-РЕЖИМ]"


def _fmt_money(value: Decimal) -> str:
    """Format with NBSP thousands separator and ₽ / − sign as in §6.4."""
    sign = "−" if value < 0 else ""
    abs_val = abs(value)
    quantized = abs_val.quantize(Decimal("1"))
    body = f"{int(quantized):,}".replace(",", " ")
    return f"{sign}{body} ₽"


def _fmt_money_signed(value: Decimal) -> str:
    sign = "+" if value >= 0 else "−"
    abs_val = abs(value)
    quantized = abs_val.quantize(Decimal("1"))
    body = f"{int(quantized):,}".replace(",", " ")
    return f"{sign}{body} ₽"


def _fmt_percent(value: Decimal) -> str:
    return f"{value.quantize(Decimal('0.1'))}%"


def format_demo_digest(day: date | None = None) -> str:
    """Morning digest for synthetic demo store with [ДЕМО-РЕЖИМ] marker."""
    rows = get_demo_rows(day)
    report_day = day or date.today()

    total_revenue = sum((r.gross_revenue for r in rows), Decimal("0"))
    total_units = sum(r.units_sold for r in rows)
    total_commission = sum((r.commission for r in rows), Decimal("0"))
    total_logistics = sum((r.logistics for r in rows), Decimal("0"))
    total_acquiring = sum((r.acquiring_other for r in rows), Decimal("0"))
    total_ad = sum((r.ad_spend for r in rows), Decimal("0"))
    total_fees = total_commission + total_logistics + total_acquiring + total_ad
    total_cogs = sum(
        (
            r.cost_price * (r.units_sold - r.units_returned)
            for r in rows
            if r.cost_price is not None
        ),
        Decimal("0"),
    )
    total_tax = sum(
        (r.gross_revenue * r.tax_rate / Decimal("100") for r in rows),
        Decimal("0"),
    )
    total_net = sum((r.net_profit for r in rows), Decimal("0"))
    fees_pct = (total_fees / total_revenue * Decimal("100")) if total_revenue > 0 else Decimal("0")
    margin_pct = (total_net / total_revenue * Decimal("100")) if total_revenue > 0 else Decimal("0")
    missing = sum(1 for r in rows if r.missing_cogs)

    top3 = sorted(rows, key=lambda r: r.net_profit, reverse=True)[:3]
    day_str = report_day.strftime("%d.%m.%Y")

    lines = [
        f"{DEMO_TAG} 📊 Сводка за вчера ({day_str})",
        f"🏪 Магазин: {DEMO_STORE_NAME}",
        "",
        f"💰 Выручка: {_fmt_money(total_revenue)} ({total_units} шт.)",
        f"📦 Удержания Ozon: −{_fmt_money(abs(total_fees))} ({_fmt_percent(fees_pct)})",
        f"  • Комиссия: −{_fmt_money(abs(total_commission))}",
        f"  • Логистика и последняя миля: −{_fmt_money(abs(total_logistics))}",
        f"  • Реклама и продвижение: −{_fmt_money(abs(total_ad))}",
        f"  • Эквайринг и прочее: −{_fmt_money(abs(total_acquiring))}",
        f"🏭 Себестоимость (COGS): −{_fmt_money(abs(total_cogs))}",
        f"🧾 Налог (6%): −{_fmt_money(abs(total_tax))}",
        "────────────────────────",
        f"✅ Чистая прибыль: {_fmt_money_signed(total_net)} (Маржа: {_fmt_percent(margin_pct)})",
        "",
        "🏆 Топ-3 по прибыли:",
    ]
    for idx, row in enumerate(top3, start=1):
        lines.append(
            f"{idx}. {row.name} — {_fmt_money_signed(row.net_profit)} "
            f"({_fmt_percent(row.margin_percent)})"
        )
    lines.append("")
    if missing:
        lines.append(
            f"⚠️ Внимание: у {missing} проданных товаров не указана себестоимость "
            "(прибыль по ним завышена). Пришлите файл /excel."
        )
    return "\n".join(lines)


def format_demo_alert() -> str:
    """Single synthetic alert with [ДЕМО-РЕЖИМ] marker (§6.5 template)."""
    alert = get_demo_alert()
    return "\n".join(
        [
            f"{DEMO_TAG} 🚨 УБЫТОЧНАЯ ПРОДАЖА",
            f"🏪 Магазин: {alert['store']}",
            f"📦 Товар: {alert['product']} (Арт: {alert['offer_id']})",
            "",
            f"Продано за вчера: {alert['units_sold']} шт. на сумму {alert['revenue']} ₽",
            f"Чистый убыток: {alert['net_profit']} ₽ ({alert['per_unit']} ₽/шт., "
            f"маржа {alert['margin_percent']}%)",
            f"Вероятная причина: {alert['reason']}.",
        ]
    )


def demo_rows_summary() -> list[DemoSkuRow]:
    return get_demo_rows()
