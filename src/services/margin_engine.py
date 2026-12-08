"""PURE margin engine — domain only.

Allowed imports: stdlib typing/dataclasses/decimal/datetime ONLY.
Forbidden: sqlalchemy, aiogram, fastapi, httpx, pydantic-network stacks.
"""

from dataclasses import dataclass
from decimal import Decimal

ZERO = Decimal("0")
HUNDRED = Decimal("100")


@dataclass(frozen=True, slots=True)
class SkuDayInput:
    """Inputs for one SKU × one day (money already non-negative)."""

    units_sold: int
    units_returned: int
    sales_sum: Decimal
    returns_sum: Decimal
    commission: Decimal
    logistics: Decimal
    acquiring: Decimal
    other: Decimal
    ad: Decimal
    tax_rate: Decimal
    cost_price: Decimal | None


@dataclass(frozen=True, slots=True)
class SkuDayResult:
    net_units: int
    gross_revenue: Decimal
    total_ozon_fees: Decimal
    tax: Decimal
    total_cogs: Decimal
    net_profit: Decimal
    margin_percent: Decimal
    missing_cogs: bool


def _abs(value: Decimal) -> Decimal:
    return value if value >= ZERO else -value


def calculate_sku_day(data: SkuDayInput) -> SkuDayResult:
    """Compute daily unit economics per AGENT_SPEC §5.1.

    net_units      = units_sold - units_returned
    gross_revenue  = sales_sum - returns_sum
    total_ozon_fees = commission + logistics + acquiring + other + ad
    tax            = gross_revenue * tax_rate / 100
    total_cogs     = cost_price * net_units; if cost_price is None → 0, missing_cogs=True
    net_profit     = gross_revenue - total_ozon_fees - tax - total_cogs
    margin_percent = net_profit / gross_revenue * 100 if gross_revenue > 0 else 0
    """
    net_units = data.units_sold - data.units_returned
    gross_revenue = _abs(data.sales_sum) - _abs(data.returns_sum)

    total_ozon_fees = (
        _abs(data.commission)
        + _abs(data.logistics)
        + _abs(data.acquiring)
        + _abs(data.other)
        + _abs(data.ad)
    )

    tax = (gross_revenue * _abs(data.tax_rate)) / HUNDRED

    if data.cost_price is None:
        total_cogs = ZERO
        missing_cogs = data.units_sold > 0
    elif net_units <= 0:
        total_cogs = ZERO
        missing_cogs = False
    else:
        total_cogs = _abs(data.cost_price) * net_units
        missing_cogs = False

    net_profit = gross_revenue - total_ozon_fees - tax - total_cogs

    if gross_revenue > ZERO:
        margin_percent = (net_profit / gross_revenue) * HUNDRED
    else:
        margin_percent = ZERO

    return SkuDayResult(
        net_units=net_units,
        gross_revenue=gross_revenue,
        total_ozon_fees=total_ozon_fees,
        tax=tax,
        total_cogs=total_cogs,
        net_profit=net_profit,
        margin_percent=margin_percent,
        missing_cogs=missing_cogs,
    )
