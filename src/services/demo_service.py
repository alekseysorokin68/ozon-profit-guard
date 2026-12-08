"""Synthetic demo dataset for /demo (no API keys, free, unlimited)."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

DEMO_STORE_NAME = "Demo Store"


@dataclass(frozen=True, slots=True)
class DemoSkuRow:
    sku: int
    offer_id: str
    name: str
    units_sold: int
    units_returned: int
    gross_revenue: Decimal
    commission: Decimal
    logistics: Decimal
    acquiring_other: Decimal
    ad_spend: Decimal
    cost_price: Decimal | None
    tax_rate: Decimal
    net_profit: Decimal
    margin_percent: Decimal
    missing_cogs: bool


def _d(value: str) -> Decimal:
    return Decimal(value)


def get_demo_rows(day: date | None = None) -> list[DemoSkuRow]:
    """5 SKUs: 3 high-margin, 1 ad-squeezed, 1 negative due to returns."""
    _ = day  # dataset is fixed; date kept for API symmetry with real digests
    return [
        DemoSkuRow(
            sku=1001,
            offer_id="TERM-1L",
            name="Термос стальной 1л",
            units_sold=40,
            units_returned=0,
            gross_revenue=_d("44400"),
            commission=_d("8880"),
            logistics=_d("6400"),
            acquiring_other=_d("1332"),
            ad_spend=_d("2000"),
            cost_price=_d("400"),
            tax_rate=_d("6"),
            net_profit=_d("12400"),
            margin_percent=_d("27.9"),
            missing_cogs=False,
        ),
        DemoSkuRow(
            sku=1002,
            offer_id="BOX-SET4",
            name="Набор контейнеров",
            units_sold=35,
            units_returned=1,
            gross_revenue=_d("33950"),
            commission=_d("6790"),
            logistics=_d("5800"),
            acquiring_other=_d("1019"),
            ad_spend=_d("1800"),
            cost_price=_d("350"),
            tax_rate=_d("6"),
            net_profit=_d("8150"),
            margin_percent=_d("24.0"),
            missing_cogs=False,
        ),
        DemoSkuRow(
            sku=1003,
            offer_id="MUG-TRV",
            name="Кружка дорожная",
            units_sold=55,
            units_returned=2,
            gross_revenue=_d("27445"),
            commission=_d("5489"),
            logistics=_d("4950"),
            acquiring_other=_d("823"),
            ad_spend=_d("1500"),
            cost_price=_d("220"),
            tax_rate=_d("6"),
            net_profit=_d("5200"),
            margin_percent=_d("18.9"),
            missing_cogs=False,
        ),
        DemoSkuRow(
            sku=1004,
            offer_id="AD-SQUEEZE",
            name="Фитнес-резинки набор",
            units_sold=60,
            units_returned=3,
            gross_revenue=_d("23940"),
            commission=_d("4788"),
            logistics=_d("4200"),
            acquiring_other=_d("718"),
            ad_spend=_d("8500"),
            cost_price=_d("180"),
            tax_rate=_d("6"),
            net_profit=_d("1200"),
            margin_percent=_d("5.0"),
            missing_cogs=False,
        ),
        DemoSkuRow(
            sku=1005,
            offer_id="CH-012",
            name="Чехол силиконовый",
            units_sold=8,
            units_returned=3,
            gross_revenue=_d("4800"),
            commission=_d("960"),
            logistics=_d("1450"),
            acquiring_other=_d("144"),
            ad_spend=_d("900"),
            cost_price=_d("150"),
            tax_rate=_d("6"),
            net_profit=_d("-640"),
            margin_percent=_d("-13.3"),
            missing_cogs=False,
        ),
    ]


def get_demo_alert() -> dict[str, str]:
    return {
        "type": "NEGATIVE_MARGIN",
        "store": DEMO_STORE_NAME,
        "product": "Чехол силиконовый",
        "offer_id": "CH-012",
        "units_sold": "8",
        "revenue": "4 800",
        "net_profit": "-640",
        "per_unit": "-80",
        "margin_percent": "-13.3",
        "reason": "обратная логистика (возвраты: 3 шт.) и рост расходов на рекламу",
    }
