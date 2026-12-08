"""Pure mapping helpers: Ozon product payloads → domain drafts / product rows."""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from src.integrations.ozon.schemas import ProductInfoItem, ProductListItem


@dataclass(frozen=True, slots=True)
class ProductDraft:
    ozon_product_id: int
    sku: int
    offer_id: str
    name: str
    current_price: Decimal


def parse_decimal(raw: str | None, default: Decimal = Decimal("0")) -> Decimal:
    if raw is None or raw.strip() == "":
        return default
    normalized = raw.strip().replace(",", ".")
    try:
        return Decimal(normalized)
    except InvalidOperation:
        return default


def draft_from_list_item(item: ProductListItem) -> ProductDraft:
    price = parse_decimal(item.price)
    return ProductDraft(
        ozon_product_id=item.id,
        sku=item.id,
        offer_id=item.offer_id,
        name=item.name or item.offer_id,
        current_price=price,
    )


def apply_info(draft: ProductDraft, info: ProductInfoItem) -> ProductDraft:
    """Overlay detailed info (price/name) onto a list-derived draft."""
    price_raw = info.price
    if price_raw is None and info.prices is not None:
        price_raw = info.prices.price
    price = parse_decimal(price_raw, default=draft.current_price)
    name = info.name or draft.name
    return ProductDraft(
        ozon_product_id=draft.ozon_product_id,
        sku=draft.sku,
        offer_id=draft.offer_id,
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
