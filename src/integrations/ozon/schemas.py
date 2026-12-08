"""Pydantic schemas for Ozon Seller API (Phase 2: auth + product catalog)."""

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


class ProductInfoItem(BaseModel):
    id: int
    offer_id: str
    name: str = ""
    price: str | None = None
    prices: ProductInfoPrices | None = None
    sku: int | None = None


class ProductInfoResponse(BaseModel):
    result: list[ProductInfoItem] = Field(default_factory=list)
