"""Pydantic schemas for Ozon Seller API (Phase 2–3: catalog + finance)."""

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field


class OzonErrorResponse(BaseModel):
    """Generic Ozon error body (code/message variants)."""

    code: int | None = None
    message: str | None = None
    details: list[dict[str, str]] | None = None


class ProductListFilter(BaseModel):
    visibility: str = "ALL"


class ProductListRequest(BaseModel):
    filter: ProductListFilter = Field(default_factory=ProductListFilter)
    limit: int = 1000
    offset: int = 0
    last_id: str = ""
    sort_by: str = ""
    sku: list[int] | None = None


class ProductListItem(BaseModel):
    id: int
    offer_id: str
    name: str = ""
    price: str | None = None
    old_price: str | None = None
    min_price: str | None = None


class ProductListResult(BaseModel):
    items: list[ProductListItem] = Field(default_factory=list)
    total: int = 0
    last_id: str = ""


class ProductListResponse(BaseModel):
    result: ProductListResult = Field(default_factory=ProductListResult)


class ProductInfoRequest(BaseModel):
    offer_id: list[str] = Field(default_factory=list)
    product_id: list[int] = Field(default_factory=list)
    sku: list[int] | None = None


class ProductInfoPrices(BaseModel):
    old_price: str | None = None
    price: str | None = None
    min_price: str | None = None


class ProductInfoSource(BaseModel):
    """Catalog source block: real Ozon SKU lives here (not product id)."""

    source: str | None = None
    sku: int | None = None
    fbo_sku: int | None = None
    fbs_sku: int | None = None
    offer_id: str | None = None


class ProductInfoItem(BaseModel):
    id: int  # product_id from /v3/product/list — NOT the finance sku
    offer_id: str
    name: str = ""
    price: str | None = None
    prices: ProductInfoPrices | None = None
    sku: int | None = None  # some responses put sku at top level
    fbo_sku: int | None = None
    fbs_sku: int | None = None
    sources: list[ProductInfoSource] = Field(default_factory=list)

    def resolve_sku(self) -> int | None:
        """Real SKU for finance matching: sources[].sku → sku → fbo/fbs_sku."""
        for source in self.sources:
            if source.sku is not None:
                return source.sku
            if source.fbo_sku is not None:
                return source.fbo_sku
            if source.fbs_sku is not None:
                return source.fbs_sku
        if self.sku is not None:
            return self.sku
        if self.fbo_sku is not None:
            return self.fbo_sku
        if self.fbs_sku is not None:
            return self.fbs_sku
        return None


class ProductInfoResponse(BaseModel):
    result: list[ProductInfoItem] = Field(default_factory=list)


# --- Finance /v3/finance/transaction/list ------------------------------------


class FinanceDateFilter(BaseModel):
    date_from: datetime = Field(alias="from")
    date_to: datetime = Field(alias="to")

    model_config = {"populate_by_name": True}


class FinanceTransactionFilter(BaseModel):
    date: FinanceDateFilter
    transaction_type: str = "all"


class FinanceTransactionRequest(BaseModel):
    filter: FinanceTransactionFilter
    page: int = 1
    page_size: int = 1000


class FinanceService(BaseModel):
    service_type: str = ""
    amount: str | None = None
    amount_float: Decimal | None = None
    publication_date: datetime | None = None


class FinanceItem(BaseModel):
    """Line item inside a finance operation — carries the real sku."""

    sku: int | None = None
    product_id: int | None = None
    offer_id: str | None = None
    quantity: int | None = None
    accruals_for_sale: str | None = None
    accruals_for_sale_float: Decimal | None = None
    sale_commission: str | None = None
    sale_commission_float: Decimal | None = None
    price: str | None = None
    price_float: Decimal | None = None


class FinanceOperation(BaseModel):
    """Real /v3/finance/transaction/list operation shape."""

    transaction_id: str = ""
    operation_type: str = ""
    operation_date: datetime | None = None
    # Net result after services (NOT gross sale revenue)
    amount: str | None = None
    amount_float: Decimal | None = None
    type: str | None = None
    items: list[FinanceItem] = Field(default_factory=list)
    services: list[FinanceService] = Field(default_factory=list)
    accrual_date: datetime | None = None
    sale_order_id: str | None = None
    # Legacy/flat fields kept optional for older payloads
    sku: int | None = None
    product_id: int | None = None
    offer_id: str | None = None
    quantity: int | None = None
    accruals_for_sale: str | None = None
    accruals_for_sale_float: Decimal | None = None
    sale_commission: str | None = None
    sale_commission_float: Decimal | None = None

    def resolve_skus(self) -> list[int]:
        """SKUs from items[] first, then flat legacy fields."""
        skus: list[int] = []
        for item in self.items:
            if item.sku is not None:
                skus.append(item.sku)
            elif item.product_id is not None:
                skus.append(item.product_id)
        if skus:
            return skus
        if self.sku is not None:
            return [self.sku]
        if self.product_id is not None:
            return [self.product_id]
        return []


class FinanceTransactionResult(BaseModel):
    operations: list[FinanceOperation] = Field(default_factory=list)
    page: int = 1
    page_size: int = 1000
    page_count: int = 1


class FinanceTransactionResponse(BaseModel):
    result: FinanceTransactionResult = Field(default_factory=FinanceTransactionResult)
