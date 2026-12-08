"""Morning digest and alert text formatters (AGENT_SPEC §6.4 / §6.5)."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from src.services.demo_service import DEMO_STORE_NAME, DemoSkuRow, get_demo_alert, get_demo_rows

DEMO_TAG = "[ДЕМО-РЕЖИМ]"
HUNDRED = Decimal("100")
MINUS = "−"  # U+2212


def _fmt_money(value: Decimal) -> str:
    """Absolute money with space thousands separator + ₽ (no sign)."""
    abs_val = abs(value).quantize(Decimal("1"))
    body = f"{int(abs_val):,}".replace(",", " ")
    return f"{body} ₽"


def _fmt_money_signed(value: Decimal) -> str:
    sign = "+" if value >= 0 else MINUS
    return f"{sign}{_fmt_money(value)}"


def _fmt_money_minus(value: Decimal) -> str:
    """Fees line: always printed with leading minus as in §6.4."""
    return f"{MINUS}{_fmt_money(value)}"


def _fmt_percent(value: Decimal) -> str:
    return f"{value.quantize(Decimal('0.1'))}%"


def _plain_money(value: Decimal) -> str:
    """Spec-sample style: hyphen-minus, space thousands (integer rubles)."""
    sign = "-" if value < 0 else ""
    av = abs(value)
    if av == av.to_integral_value():
        body = f"{int(av):,}".replace(",", " ")
    else:
        # Keep one decimal with period for per-unit non-integers rare case
        body = str(av.quantize(Decimal("0.1")))
    return f"{sign}{body}"


def _plain_percent(value: Decimal) -> str:
    """Percent with period decimal as in §6.5 sample (-13.3%)."""
    sign = "-" if value < 0 else ""
    av = abs(value).quantize(Decimal("0.1"))
    return f"{sign}{av}"


@dataclass(frozen=True, slots=True)
class DigestTotals:
    day: date
    store_name: str
    revenue: Decimal
    units: int
    commission: Decimal
    logistics: Decimal
    ad: Decimal
    acquiring_other: Decimal
    cogs: Decimal
    tax: Decimal
    tax_rate: Decimal
    net_profit: Decimal
    missing_cogs_count: int
    top_products: Sequence[tuple[str, Decimal, Decimal]] = field(default_factory=tuple)
    # (name, net_profit, margin_percent)


def format_digest(totals: DigestTotals) -> str:
    """Morning digest strictly per AGENT_SPEC §6.4."""
    fees = totals.commission + totals.logistics + totals.ad + totals.acquiring_other
    fees_pct = (fees / totals.revenue * HUNDRED) if totals.revenue > 0 else Decimal("0")
    margin_pct = (
        totals.net_profit / totals.revenue * HUNDRED if totals.revenue > 0 else Decimal("0")
    )
    day_str = totals.day.strftime("%d.%m.%Y")
    tax_rate_str = totals.tax_rate.quantize(Decimal("1"))

    lines = [
        f"📊 Сводка за вчера ({day_str})",
        f"🏪 Магазин: {totals.store_name}",
        "",
        f"💰 Выручка: {_fmt_money(totals.revenue)} ({totals.units} шт.)",
        f"📦 Удержания Ozon: {_fmt_money_minus(fees)} ({_fmt_percent(fees_pct)})",
        f"  • Комиссия: {_fmt_money_minus(totals.commission)}",
        f"  • Логистика и последняя миля: {_fmt_money_minus(totals.logistics)}",
        f"  • Реклама и продвижение: {_fmt_money_minus(totals.ad)}",
        f"  • Эквайринг и прочее: {_fmt_money_minus(totals.acquiring_other)}",
        f"🏭 Себестоимость (COGS): {_fmt_money_minus(totals.cogs)}",
        f"🧾 Налог ({tax_rate_str}%): {_fmt_money_minus(totals.tax)}",
        "────────────────────────",
        (
            f"✅ Чистая прибыль: {_fmt_money_signed(totals.net_profit)} "
            f"(Маржа: {_fmt_percent(margin_pct)})"
        ),
        "",
        "🏆 Топ-3 по прибыли:",
    ]
    for idx, (name, profit, margin) in enumerate(totals.top_products[:3], start=1):
        lines.append(f"{idx}. {name} — {_fmt_money_signed(profit)} ({_fmt_percent(margin)})")
    lines.append("")
    if totals.missing_cogs_count > 0:
        lines.append(
            f"⚠️ Внимание: у {totals.missing_cogs_count} проданных товаров "
            "не указана себестоимость (прибыль по ним завышена). Пришлите файл /excel."
        )
    return "\n".join(lines)


@dataclass(frozen=True, slots=True)
class NegativeAlertPayload:
    store_name: str
    product_name: str
    offer_id: str
    units_sold: int
    revenue: Decimal
    net_profit: Decimal
    margin_percent: Decimal
    units_returned: int
    reason: str | None = None


def format_negative_alert(payload: NegativeAlertPayload) -> str:
    """NEGATIVE_MARGIN alert strictly per AGENT_SPEC §6.5."""
    per_unit = (
        payload.net_profit / Decimal(payload.units_sold) if payload.units_sold else Decimal("0")
    )
    reason = payload.reason
    if reason is None:
        reason = (
            f"обратная логистика (возвраты: {payload.units_returned} шт.) "
            "и рост расходов на рекламу"
        )
    return "\n".join(
        [
            "🚨 УБЫТОЧНАЯ ПРОДАЖА",
            f"🏪 Магазин: {payload.store_name}",
            f"📦 Товар: {payload.product_name} (Арт: {payload.offer_id})",
            "",
            (
                f"Продано за вчера: {payload.units_sold} шт. "
                f"на сумму {_plain_money(payload.revenue)} ₽"
            ),
            (
                f"Чистый убыток: {_plain_money(payload.net_profit)} ₽ "
                f"({_plain_money(per_unit)} ₽/шт., "
                f"маржа {_plain_percent(payload.margin_percent)}%)"
            ),
            f"Вероятная причина: {reason}.",
        ]
    )


@dataclass(frozen=True, slots=True)
class MarginDropPayload:
    store_name: str
    product_name: str
    offer_id: str
    margin_percent: Decimal
    avg_margin_7d: Decimal
    min_margin_threshold: Decimal


def format_margin_drop_alert(payload: MarginDropPayload) -> str:
    drop = payload.avg_margin_7d - payload.margin_percent
    return "\n".join(
        [
            "📉 ПАДЕНИЕ МАРЖИ",
            f"🏪 Магазин: {payload.store_name}",
            f"📦 Товар: {payload.product_name} (Арт: {payload.offer_id})",
            "",
            (
                f"Маржа вчера: {payload.margin_percent.quantize(Decimal('0.1'))}% "
                f"(порог {payload.min_margin_threshold.quantize(Decimal('0.1'))}%)"
            ),
            (
                f"Средняя за 7 дней: {payload.avg_margin_7d.quantize(Decimal('0.1'))}% "
                f"(падение {drop.quantize(Decimal('0.1'))} п.п.)"
            ),
            "Рекомендация: проверьте себестоимость, рекламу и удержания Ozon.",
        ]
    )


# Alias used by scheduler / callers
format_alert = format_negative_alert


# --- Demo formatters (Phase 1) ------------------------------------------------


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
    total_cogs = sum(
        (
            r.cost_price * (r.units_sold - r.units_returned)
            for r in rows
            if r.cost_price is not None
        ),
        Decimal("0"),
    )
    total_tax = sum((r.gross_revenue * r.tax_rate / HUNDRED for r in rows), Decimal("0"))
    total_net = sum((r.net_profit for r in rows), Decimal("0"))
    missing = sum(1 for r in rows if r.missing_cogs)
    top3 = sorted(rows, key=lambda r: r.net_profit, reverse=True)[:3]

    totals = DigestTotals(
        day=report_day,
        store_name=DEMO_STORE_NAME,
        revenue=total_revenue,
        units=total_units,
        commission=total_commission,
        logistics=total_logistics,
        ad=total_ad,
        acquiring_other=total_acquiring,
        cogs=total_cogs,
        tax=total_tax,
        tax_rate=Decimal("6"),
        net_profit=total_net,
        missing_cogs_count=missing,
        top_products=tuple((r.name, r.net_profit, r.margin_percent) for r in top3),
    )
    return f"{DEMO_TAG} " + format_digest(totals)


def format_demo_alert() -> str:
    """Single synthetic alert with [ДЕМО-РЕЖИМ] marker (§6.5 template)."""
    alert = get_demo_alert()
    payload = NegativeAlertPayload(
        store_name=alert["store"],
        product_name=alert["product"],
        offer_id=alert["offer_id"],
        units_sold=int(alert["units_sold"]),
        revenue=Decimal(alert["revenue"].replace(" ", "")),
        net_profit=Decimal(alert["net_profit"]),
        margin_percent=Decimal(alert["margin_percent"]),
        units_returned=3,
        reason=alert["reason"],
    )
    return f"{DEMO_TAG} " + format_negative_alert(payload)


def demo_rows_summary() -> list[DemoSkuRow]:
    return get_demo_rows()
