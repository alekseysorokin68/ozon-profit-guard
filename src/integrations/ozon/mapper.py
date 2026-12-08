"""Pure mapping helpers: Ozon payloads → domain aggregates.

Finance endpoint (Phase 3.0, verified 2026-12-08):
- Chosen: ``POST /v3/finance/transaction/list`` (current Seller API).
- Real response: operations carry line ``items[]`` with ``sku``;
  gross sale revenue is ``accruals_for_sale``; sale fee is ``sale_commission``;
  top-level ``amount`` is the net after services (not gross revenue).
- Catalog: ``/v3/product/list`` returns product_id; real finance SKU comes
  from ``/v3/product/info/list`` (``sources[].sku`` / ``sku`` / fbo/fbs_sku).
- Sign normalization: fees/returns arrive negative → stored as positive
  absolute values; sales revenue stored as positive ``sales_sum``.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

from src.integrations.ozon.schemas import (
    FinanceItem,
    FinanceOperation,
    FinanceService,
    ProductInfoItem,
    ProductListItem,
)


@dataclass(frozen=True, slots=True)
class ProductDraft:
    ozon_product_id: int
    sku: int
    offer_id: str
    name: str
    current_price: Decimal


@dataclass(slots=True)
class SkuDayAgg:
    """Per-SKU aggregation for one calendar day (all money positive)."""

    sku: int
    units_sold: int = 0
    units_returned: int = 0
    sales_sum: Decimal = Decimal("0")
    returns_sum: Decimal = Decimal("0")
    commission: Decimal = Decimal("0")
    logistics: Decimal = Decimal("0")
    acquiring: Decimal = Decimal("0")
    other: Decimal = Decimal("0")
    ad: Decimal = Decimal("0")

    @property
    def total_fees(self) -> Decimal:
        return self.commission + self.logistics + self.acquiring + self.other + self.ad


def parse_decimal(raw: str | None, default: Decimal = Decimal("0")) -> Decimal:
    if raw is None or raw.strip() == "":
        return default
    normalized = raw.strip().replace("\u00a0", "").replace(" ", "").replace(",", ".")
    try:
        return Decimal(normalized)
    except InvalidOperation:
        return default


def draft_from_list_item(item: ProductListItem) -> ProductDraft:
    """Catalog list item: ``id`` is product_id; sku filled later from info/list."""
    price = parse_decimal(item.price)
    return ProductDraft(
        ozon_product_id=item.id,
        sku=item.id,  # provisional; apply_info() replaces with real SKU
        offer_id=item.offer_id,
        name=item.name or item.offer_id,
        current_price=price,
    )


def apply_info(draft: ProductDraft, info: ProductInfoItem) -> ProductDraft:
    """Overlay price/name and, critically, the real finance SKU from info/list."""
    price_raw = info.price
    if price_raw is None and info.prices is not None:
        price_raw = info.prices.price
    price = parse_decimal(price_raw, default=draft.current_price)
    name = info.name or draft.name
    resolved_sku = info.resolve_sku()
    sku = resolved_sku if resolved_sku is not None else draft.sku
    return ProductDraft(
        ozon_product_id=draft.ozon_product_id,
        sku=sku,
        offer_id=info.offer_id or draft.offer_id,
        name=name,
        current_price=price,
    )


def merge_catalog(
    items: list[ProductListItem],
    infos: list[ProductInfoItem],
) -> list[ProductDraft]:
    """Join product/list with product/info/list by product id."""
    info_by_id = {info.id: info for info in infos}
    drafts: list[ProductDraft] = []
    for item in items:
        draft = draft_from_list_item(item)
        info = info_by_id.get(item.id)
        if info is not None:
            draft = apply_info(draft, info)
        drafts.append(draft)
    return drafts


# --- Finance classification ---------------------------------------------------

_COMMISSION_MARKERS = (
    "commission",
    "sale_fee",
    "commission_sale",
    "premium",
    "acquisition_fee",
)
_LOGISTICS_MARKERS = (
    "delivery",
    "last_mile",
    "logistic",
    "fbs_delivery",
    "ff_delivery",
    "reverse",
    "return_delivery",
    "acceptance",
    "storage",
    "pickup",
)
_ACQUIRING_MARKERS = ("acquiring", "card", "payment", "processing_fee")
_AD_MARKERS = (
    "advertisement",
    "promotion",
    "promote",
    "ads",
    "performance",
    "search_promotion",
    "price_promotion",
)
_RETURN_MARKERS = ("return", "refund", "cancellation")
_SALE_MARKERS = ("sale", "marketplace", "order", "purchase", "sales")


def _service_amount(service: FinanceService) -> Decimal:
    if service.amount_float is not None:
        return abs(service.amount_float)
    return abs(parse_decimal(service.amount))


def _classify_service(service_type: str) -> str:
    lowered = service_type.lower()
    if any(m in lowered for m in _AD_MARKERS):
        return "ad"
    if any(m in lowered for m in _ACQUIRING_MARKERS):
        return "acquiring"
    if any(m in lowered for m in _COMMISSION_MARKERS):
        return "commission"
    if any(m in lowered for m in _LOGISTICS_MARKERS):
        return "logistics"
    return "other"


def _operation_amount(op: FinanceOperation) -> Decimal:
    """Net amount after services — NOT gross sale revenue."""
    if op.amount_float is not None:
        return op.amount_float
    return parse_decimal(op.amount)


def _item_sale_revenue(item: FinanceItem) -> Decimal:
    if item.accruals_for_sale_float is not None:
        return abs(item.accruals_for_sale_float)
    return abs(parse_decimal(item.accruals_for_sale))


def _item_sale_commission(item: FinanceItem) -> Decimal:
    if item.sale_commission_float is not None:
        return abs(item.sale_commission_float)
    return abs(parse_decimal(item.sale_commission))


def _operation_sale_revenue(op: FinanceOperation) -> Decimal:
    """Gross revenue before fees: sum of items[].accruals_for_sale."""
    if op.items:
        return sum((_item_sale_revenue(i) for i in op.items), Decimal("0"))
    if op.accruals_for_sale_float is not None:
        return abs(op.accruals_for_sale_float)
    return abs(parse_decimal(op.accruals_for_sale))


def _operation_sale_commission(op: FinanceOperation) -> Decimal:
    if op.items:
        return sum((_item_sale_commission(i) for i in op.items), Decimal("0"))
    if op.sale_commission_float is not None:
        return abs(op.sale_commission_float)
    return abs(parse_decimal(op.sale_commission))


def _operation_skus(op: FinanceOperation) -> list[int]:
    """Prefer items[].sku (real finance SKU), then flat fields."""
    return op.resolve_skus()


def _operation_quantity(op: FinanceOperation) -> int:
    if op.items:
        total = sum(i.quantity or 1 for i in op.items)
        return max(total, 1)
    if op.quantity and op.quantity > 0:
        return op.quantity
    return 1


def _is_return(op: FinanceOperation, amount: Decimal) -> bool:
    type_hint = f"{op.operation_type} {op.type or ''}".lower()
    if any(m in type_hint for m in _RETURN_MARKERS):
        return True
    if amount < 0 and any(
        any(m in s.service_type.lower() for m in _RETURN_MARKERS) for s in op.services
    ):
        return True
    return False


def _is_sale(op: FinanceOperation) -> bool:
    """Sale if operation has positive accruals_for_sale (gross revenue)."""
    if _operation_sale_revenue(op) > 0 and not _is_return(op, _operation_amount(op)):
        return True
    type_hint = f"{op.operation_type} {op.type or ''}".lower()
    if any(m in type_hint for m in _RETURN_MARKERS):
        return False
    amount = _operation_amount(op)
    if amount > 0 and any(m in type_hint for m in _SALE_MARKERS):
        return True
    if amount > 0 and op.operation_type.lower() in {"", "marketplace", "sale", "fbs"}:
        return True
    return amount > 0 and not op.services and _operation_sale_revenue(op) > 0


def aggregate_transactions(
    ops: Iterable[FinanceOperation],
    day: date,
) -> dict[int, SkuDayAgg]:
    """Aggregate finance operations → per-SKU day totals for ``day``.

    - Gross revenue: ``items[].accruals_for_sale`` (not top-level amount).
    - Sale commission: ``items[].sale_commission`` (+ services COMMISSION*).
    - All money stored non-negative (fees to subtract later).
    """
    by_sku: dict[int, SkuDayAgg] = {}
    for op in ops:
        if op.operation_date is not None and op.operation_date.date() != day:
            if op.accrual_date is None or op.accrual_date.date() != day:
                continue
        elif op.operation_date is None and op.accrual_date is not None:
            if op.accrual_date.date() != day:
                continue

        skus = _operation_skus(op)
        if not skus:
            continue

        amount = _operation_amount(op)
        sale_revenue = _operation_sale_revenue(op)
        sale_commission = _operation_sale_commission(op)
        qty = _operation_quantity(op)
        is_return = _is_return(op, amount)
        is_sale = _is_sale(op)

        # Split multi-item ops across skus evenly only if >1 distinct sku;
        # single-sku ops (common case) get full amounts.
        n = len(skus)
        for sku in skus:
            agg = by_sku.get(sku)
            if agg is None:
                agg = SkuDayAgg(sku=sku)
                by_sku[sku] = agg

            share_revenue = sale_revenue / n if n else sale_revenue
            share_commission = sale_commission / n if n else sale_commission
            share_qty = max(qty // n, 1) if n else qty

            if is_return:
                agg.units_returned += share_qty
                # Prefer explicit return magnitude from amount when present
                ret = abs(amount) if amount < 0 else share_revenue
                agg.returns_sum += ret / n if n else ret
            elif is_sale or sale_revenue > 0:
                agg.units_sold += share_qty
                agg.sales_sum += share_revenue

            # Sale commission from items/flat field → commission bucket
            if share_commission > 0:
                agg.commission += share_commission

        # Operation-level services (delivery, ads, acquiring, …)
        # Attribute to first sku when single, or split equally.
        for service in op.services:
            bucket = _classify_service(service.service_type)
            value = _service_amount(service)
            # sale_commission often also appears as a service — avoid double count
            # if we already added item-level sale_commission and this is pure commission
            for sku in skus:
                agg = by_sku[sku]
                share = value / n if n else value
                if bucket == "commission":
                    # Only add service commission if it is NOT the sale_commission duplicate
                    if not _is_sale_commission_service(service, sale_commission, n):
                        agg.commission += share
                elif bucket == "logistics":
                    agg.logistics += share
                elif bucket == "acquiring":
                    agg.acquiring += share
                elif bucket == "ad":
                    agg.ad += share
                else:
                    agg.other += share

        # Net amount with no services and no sale revenue → other fee
        if amount < 0 and not op.services and sale_revenue == 0 and not is_return:
            share = abs(amount) / n if n else abs(amount)
            for sku in skus:
                by_sku[sku].other += share

    return by_sku


def _is_sale_commission_service(
    service: FinanceService,
    total_sale_commission: Decimal,
    n: int,
) -> bool:
    """True when service looks like the top-level sale_commission already counted."""
    if total_sale_commission <= 0:
        return False
    lowered = service.service_type.lower()
    if not any(m in lowered for m in ("commission", "sale_fee")):
        return False
    # If service amount ≈ sale_commission, treat as duplicate
    svc = _service_amount(service)
    expected = total_sale_commission / n if n else total_sale_commission
    return abs(svc - expected) < Decimal("0.01") or svc == total_sale_commission


def empty_agg(sku: int) -> SkuDayAgg:
    return SkuDayAgg(sku=sku)
