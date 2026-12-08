"""Ozon Seller API async client (Phase 2: ping + full product catalog)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import httpx
from tenacity import (
    AsyncRetrying,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential,
)

from src.core.exceptions import OzonApiError, OzonAuthError
from src.integrations.ozon.mapper import ProductDraft, draft_from_list_item, merge_catalog
from src.integrations.ozon.schemas import (
    FinanceDateFilter,
    FinanceOperation,
    FinanceTransactionFilter,
    FinanceTransactionRequest,
    FinanceTransactionResponse,
    OzonErrorResponse,
    ProductInfoRequest,
    ProductInfoResponse,
    ProductListRequest,
    ProductListResponse,
)

_RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})
_PAGE_SIZE = 1000
_MAX_PAGES = 50
_FINANCE_PAGE_SIZE = 1000
_FINANCE_MAX_PAGES = 100
# Phase 3.0: verified current Seller API path (v1 is legacy; both on gateway).
FINANCE_TRANSACTIONS_PATH = "/v3/finance/transaction/list"


def _is_retryable(exc: BaseException) -> bool:
    if isinstance(exc, OzonAuthError):
        return False
    if isinstance(exc, OzonApiError):
        return exc.status_code in _RETRYABLE_STATUS
    if isinstance(exc, httpx.TransportError | httpx.TimeoutException):
        return True
    return False


def _error_message(payload: object, fallback: str) -> str:
    if isinstance(payload, dict):
        try:
            parsed = OzonErrorResponse.model_validate(payload)
        except Exception:  # noqa: BLE001 — non-Ozon error body
            return fallback
        if parsed.message:
            return parsed.message
        if parsed.code is not None:
            return f"Ozon error {parsed.code}"
    return fallback


class OzonClient:
    """Minimal Seller API client with Client-Id / Api-Key headers."""

    def __init__(
        self,
        base_url: str,
        client_id: str,
        api_key: str,
        http: httpx.AsyncClient | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._client_id = client_id
        self._api_key = api_key
        self._owns_http = http is None
        self._http = http or httpx.AsyncClient(timeout=30.0)

    @property
    def headers(self) -> dict[str, str]:
        return {
            "Client-Id": self._client_id,
            "Api-Key": self._api_key,
            "Content-Type": "application/json",
        }

    async def aclose(self) -> None:
        if self._owns_http:
            await self._http.aclose()

    async def __aenter__(self) -> OzonClient:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()

    async def _post(self, path: str, body: dict[str, Any]) -> object:
        url = f"{self._base_url}{path}"
        async for attempt in AsyncRetrying(
            stop=stop_after_attempt(4),
            wait=wait_exponential(multiplier=0.4, max=8),
            retry=retry_if_exception(_is_retryable),
            reraise=True,
        ):
            with attempt:
                response = await self._http.post(url, json=body, headers=self.headers)
                if response.status_code in (401, 403):
                    raise OzonAuthError(
                        _error_message(
                            _safe_json(response),
                            f"Ozon auth failed ({response.status_code})",
                        )
                    )
                if response.status_code in _RETRYABLE_STATUS:
                    raise OzonApiError(
                        _error_message(
                            _safe_json(response),
                            f"Ozon temporary error ({response.status_code})",
                        ),
                        status_code=response.status_code,
                    )
                if response.status_code >= 400:
                    raise OzonApiError(
                        _error_message(
                            _safe_json(response),
                            f"Ozon API error ({response.status_code})",
                        ),
                        status_code=response.status_code,
                    )
                return response.json()
        raise OzonApiError("Ozon request failed after retries", status_code=0)

    async def ping(self) -> None:
        """Cheap read-only auth check (product/list, limit=1)."""
        body = ProductListRequest(limit=1).model_dump(
            exclude_none=True, exclude={"sku", "offset", "sort_by"}
        )
        await self._post("/v3/product/list", body)

    async def sync_products(self) -> list[ProductDraft]:
        """Fetch full catalog via cursor pagination (last_id) + product/info/list."""
        items: list[Any] = []
        last_id = ""
        for _page in range(_MAX_PAGES):
            body = ProductListRequest(limit=_PAGE_SIZE, last_id=last_id).model_dump(
                exclude_none=True, exclude={"sku", "offset", "sort_by"}
            )
            body["filter"] = {"visibility": "ALL"}
            data = await self._post("/v3/product/list", body)
            parsed = ProductListResponse.model_validate(data)
            page_items = parsed.result.items
            items.extend(page_items)
            next_last_id = parsed.result.last_id
            if not page_items or not next_last_id or next_last_id == last_id:
                break
            last_id = next_last_id

        drafts = [draft_from_list_item(i) for i in items]

        # Enrich with product/info/list in chunks
        infos: list[Any] = []
        product_ids = [d.ozon_product_id for d in drafts]
        for start in range(0, len(product_ids), _PAGE_SIZE):
            chunk = product_ids[start : start + _PAGE_SIZE]
            if not chunk:
                continue
            info_body = ProductInfoRequest(product_id=chunk).model_dump(exclude_none=True)
            info_data = await self._post("/v3/product/info/list", info_body)
            infos.extend(ProductInfoResponse.model_validate(info_data).result)

        return merge_catalog(items, infos)

    async def fetch_transactions(
        self,
        date_from: datetime,
        date_to: datetime,
    ) -> list[FinanceOperation]:
        """Fetch all finance operations for [date_from, date_to] with pagination."""
        operations: list[FinanceOperation] = []
        page = 1
        page_count = 1
        for _ in range(_FINANCE_MAX_PAGES):
            body = FinanceTransactionRequest(
                filter=FinanceTransactionFilter(
                    date=FinanceDateFilter(**{"from": date_from, "to": date_to})
                ),
                page=page,
                page_size=_FINANCE_PAGE_SIZE,
            ).model_dump(mode="json", exclude_none=True)
            data = await self._post(FINANCE_TRANSACTIONS_PATH, body)
            parsed = FinanceTransactionResponse.model_validate(data)
            operations.extend(parsed.result.operations)
            page_count = max(parsed.result.page_count, 1)
            if page >= page_count or not parsed.result.operations:
                break
            page += 1
        return operations


def _safe_json(response: httpx.Response) -> object:
    try:
        return response.json()
    except ValueError:
        return None
