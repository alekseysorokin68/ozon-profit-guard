"""Catalog mapping: product_id vs real finance SKU from info/list."""

from decimal import Decimal

from src.integrations.ozon.mapper import apply_info, draft_from_list_item, merge_catalog
from src.integrations.ozon.schemas import ProductInfoItem, ProductListItem


def test_draft_provisional_sku_is_product_id() -> None:
    draft = draft_from_list_item(ProductListItem(id=111, offer_id="A", price="100"))
    assert draft.ozon_product_id == 111
    assert draft.sku == 111  # provisional until apply_info


def test_apply_info_overwrites_sku_from_sources() -> None:
    draft = draft_from_list_item(ProductListItem(id=111, offer_id="A", price="100"))
    info = ProductInfoItem.model_validate(
        {
            "id": 111,
            "offer_id": "A",
            "name": "Item",
            "price": "120",
            "sources": [{"source": "fbs", "sku": 999}],
        }
    )
    merged = apply_info(draft, info)
    assert merged.sku == 999
    assert merged.ozon_product_id == 111
    assert merged.current_price == Decimal("120")


def test_resolve_sku_priority_sources_then_top_level() -> None:
    info = ProductInfoItem.model_validate(
        {
            "id": 1,
            "offer_id": "X",
            "sku": 10,
            "sources": [{"sku": 20}],
        }
    )
    assert info.resolve_sku() == 20

    info2 = ProductInfoItem.model_validate({"id": 1, "offer_id": "X", "sku": 10})
    assert info2.resolve_sku() == 10

    info3 = ProductInfoItem.model_validate({"id": 1, "offer_id": "X", "fbo_sku": 30})
    assert info3.resolve_sku() == 30


def test_merge_catalog_joins_by_product_id_sets_real_sku() -> None:
    items = [
        ProductListItem(id=111, offer_id="A", price="100"),
        ProductListItem(id=222, offer_id="B", price="200"),
    ]
    infos = [
        ProductInfoItem.model_validate({"id": 111, "offer_id": "A", "sources": [{"sku": 999}]}),
        # 222 has no info → provisional sku remains product_id
    ]
    drafts = merge_catalog(items, infos)
    by_pid = {d.ozon_product_id: d for d in drafts}
    assert by_pid[111].sku == 999
    assert by_pid[222].sku == 222
