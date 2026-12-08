"""Finance transaction aggregation tests with realistic Ozon fixture JSON."""

import json
from datetime import UTC, datetime
from decimal import Decimal

from src.integrations.ozon.mapper import aggregate_transactions, apply_info, draft_from_list_item
from src.integrations.ozon.schemas import (
    FinanceOperation,
    FinanceService,
    ProductInfoItem,
    ProductListItem,
)

# Realistic /v3/finance/transaction/list operation shape (Ozon Seller API):
# sku is inside items[], gross revenue = accruals_for_sale,
# sale commission = sale_commission, amount = net after services.
REALISTIC_TRANSACTION_JSON = {
    "result": {
        "operations": [
            {
                "transaction_id": "1733560001",
                "operation_type": "marketplace",
                "operation_date": "2026-12-07T14:30:00Z",
                "amount": "4100.00",
                "type": "order",
                "sale_order_id": "48001234-0001",
                "items": [
                    {
                        "sku": 987654321,
                        "product_id": 111222333,
                        "offer_id": "TERM-1L",
                        "quantity": 2,
                        "accruals_for_sale": "5000.00",
                        "sale_commission": "-500.00",
                        "price": "2500.00",
                    }
                ],
                "services": [
                    {"service_type": "FBS_DELIVERY", "amount": "-300.00"},
                    {"service_type": "LAST_MILE", "amount": "-100.00"},
                    {"service_type": "ACQUIRING", "amount": "-50.00"},
                    {"service_type": "ADVERTISEMENT", "amount": "-200.00"},
                    {"service_type": "PROCESSING", "amount": "-50.00"},
                ],
            }
        ],
        "page": 1,
        "page_size": 1000,
        "page_count": 1,
    }
}


def _op(
    *,
    sku: int | None = 101,
    amount: str = "1000",
    operation_type: str = "marketplace",
    services: list[FinanceService] | None = None,
    day: datetime | None = None,
    quantity: int | None = None,
    items: list[dict[str, object]] | None = None,
    accruals_for_sale: str | None = None,
    sale_commission: str | None = None,
) -> FinanceOperation:
    payload: dict[str, object] = {
        "transaction_id": "t1",
        "operation_type": operation_type,
        "operation_date": day or datetime(2026, 12, 7, 12, 0, tzinfo=UTC),
        "amount": amount,
        "quantity": quantity,
        "services": services or [],
    }
    if items is not None:
        payload["items"] = items
    else:
        payload["sku"] = sku
        payload["accruals_for_sale"] = accruals_for_sale
        payload["sale_commission"] = sale_commission
    if accruals_for_sale is not None and items is None:
        payload["accruals_for_sale"] = accruals_for_sale
    if sale_commission is not None and items is None:
        payload["sale_commission"] = sale_commission
    return FinanceOperation.model_validate(payload)


def test_realistic_fixture_ozon_transaction() -> None:
    """Full parse of a realistic Ozon finance payload."""
    parsed = FinanceOperation.model_validate(
        REALISTIC_TRANSACTION_JSON["result"]["operations"][0]  # type: ignore[index]
    )
    day = datetime(2026, 12, 7, tzinfo=UTC).date()
    aggs = aggregate_transactions([parsed], day)

    # sku must come from items[].sku, NOT product_id
    assert 987654321 in aggs
    assert 111222333 not in aggs

    agg = aggs[987654321]
    # Gross revenue from accruals_for_sale, NOT net amount (4100)
    assert agg.sales_sum == Decimal("5000.00")
    # Sale commission from items[].sale_commission
    assert agg.commission == Decimal("500.00")
    # Other services
    assert agg.logistics == Decimal("400.00")  # FBS_DELIVERY 300 + LAST_MILE 100
    assert agg.acquiring == Decimal("50.00")
    assert agg.ad == Decimal("200.00")
    assert agg.other == Decimal("50.00")  # PROCESSING
    # Net amount 4100 = 5000 - 500 - 300 - 100 - 50 - 200 - 50 (sanity)
    assert agg.units_sold == 2


def test_revenue_uses_accruals_not_amount() -> None:
    op = _op(
        items=[
            {
                "sku": 55,
                "quantity": 1,
                "accruals_for_sale": "1000.00",
                "sale_commission": "-100.00",
            }
        ],
        amount="900.00",  # net — must NOT be used as sales_sum
        operation_type="marketplace",
    )
    aggs = aggregate_transactions([op], datetime(2026, 12, 7).date())
    assert aggs[55].sales_sum == Decimal("1000.00")
    assert aggs[55].sales_sum != Decimal("900.00")
    assert aggs[55].commission == Decimal("100.00")


def test_sku_from_items_not_product_id() -> None:
    op = _op(
        items=[
            {"sku": 777, "product_id": 888, "accruals_for_sale": "100", "quantity": 1},
        ],
        amount="100",
    )
    aggs = aggregate_transactions([op], datetime(2026, 12, 7).date())
    assert 777 in aggs
    assert 888 not in aggs


def test_catalog_sku_from_info_sources() -> None:
    """product/list id ≠ finance sku; info/list sources[].sku wins."""
    list_item = ProductListItem(id=111222333, offer_id="TERM-1L", name="Термос", price="2500")
    draft = draft_from_list_item(list_item)
    assert draft.sku == 111222333  # provisional product_id

    info = ProductInfoItem.model_validate(
        {
            "id": 111222333,
            "offer_id": "TERM-1L",
            "name": "Термос стальной 1л",
            "price": "2500.00",
            "sources": [
                {"source": "fbs", "sku": 987654321, "fbs_sku": 987654321},
            ],
        }
    )
    merged = apply_info(draft, info)
    assert merged.sku == 987654321  # real finance SKU
    assert merged.ozon_product_id == 111222333
    assert merged.name == "Термос стальной 1л"


def test_catalog_sku_top_level_fallback() -> None:
    draft = draft_from_list_item(ProductListItem(id=1, offer_id="A"))
    info = ProductInfoItem.model_validate({"id": 1, "offer_id": "A", "sku": 42})
    assert apply_info(draft, info).sku == 42


def test_catalog_sku_fbo_sku_fallback() -> None:
    draft = draft_from_list_item(ProductListItem(id=1, offer_id="A"))
    info = ProductInfoItem.model_validate({"id": 1, "offer_id": "A", "fbo_sku": 43})
    assert apply_info(draft, info).sku == 43


def test_sale_commission_not_double_counted_with_service() -> None:
    op = _op(
        items=[
            {
                "sku": 10,
                "accruals_for_sale": "1000",
                "sale_commission": "-100",
                "quantity": 1,
            }
        ],
        amount="900",
        services=[
            FinanceService(service_type="COMMISSION", amount="-100"),
            FinanceService(service_type="FBS_DELIVERY", amount="-50"),
        ],
    )
    aggs = aggregate_transactions([op], datetime(2026, 12, 7).date())
    # Exactly 100 — not 200 from double count
    assert aggs[10].commission == Decimal("100")
    assert aggs[10].logistics == Decimal("50")


def test_sale_and_fees_aggregation_legacy_flat() -> None:
    ops = [
        _op(
            accruals_for_sale="5000",
            sale_commission="-500",
            amount="4000",
            operation_type="marketplace",
            quantity=2,
            services=[
                FinanceService(service_type="FBS_DELIVERY", amount="-300"),
                FinanceService(service_type="ACQUIRING", amount="-50"),
                FinanceService(service_type="ADVERTISEMENT", amount="-200"),
                FinanceService(service_type="SOME_OTHER", amount="-10"),
            ],
        )
    ]
    aggs = aggregate_transactions(ops, datetime(2026, 12, 7).date())
    agg = aggs[101]
    assert agg.units_sold == 2
    assert agg.sales_sum == Decimal("5000")
    assert agg.commission == Decimal("500")
    assert agg.logistics == Decimal("300")
    assert agg.acquiring == Decimal("50")
    assert agg.ad == Decimal("200")
    assert agg.other == Decimal("10")


def test_return_operation() -> None:
    ops = [
        _op(amount="-800", operation_type="return", quantity=1, accruals_for_sale=None),
    ]
    # Explicit return without items
    op = FinanceOperation.model_validate(
        {
            "transaction_id": "r1",
            "operation_type": "return",
            "operation_date": "2026-12-07T12:00:00Z",
            "amount": "-800",
            "sku": 101,
            "quantity": 1,
        }
    )
    aggs = aggregate_transactions([op], datetime(2026, 12, 7).date())
    agg = aggs[101]
    assert agg.units_returned == 1
    assert agg.returns_sum == Decimal("800")
    assert agg.units_sold == 0
    _ = ops


def test_filters_out_other_days() -> None:
    ops = [
        _op(day=datetime(2026, 12, 6, 10, 0, tzinfo=UTC), accruals_for_sale="100"),
        _op(day=datetime(2026, 12, 7, 10, 0, tzinfo=UTC), accruals_for_sale="100"),
    ]
    aggs = aggregate_transactions(ops, datetime(2026, 12, 7).date())
    assert aggs[101].units_sold == 1


def test_multiple_skus() -> None:
    ops = [
        _op(sku=1, accruals_for_sale="100", amount="100"),
        _op(sku=2, accruals_for_sale="200", amount="200"),
    ]
    aggs = aggregate_transactions(ops, datetime(2026, 12, 7).date())
    assert set(aggs) == {1, 2}
    assert aggs[2].sales_sum == Decimal("200")


def test_reverse_logistics_bucketed_as_logistics() -> None:
    ops = [
        _op(
            amount="0",
            operation_type="marketplace",
            accruals_for_sale="0",
            services=[
                FinanceService(service_type="REVERSE_DELIVERY_FBS", amount="-40"),
            ],
        )
    ]
    aggs = aggregate_transactions(ops, datetime(2026, 12, 7).date())
    assert aggs[101].logistics == Decimal("40")


def test_fixture_is_valid_json() -> None:
    raw = json.dumps(REALISTIC_TRANSACTION_JSON)
    assert "accruals_for_sale" in raw
    assert "sale_commission" in raw
    assert "items" in raw
