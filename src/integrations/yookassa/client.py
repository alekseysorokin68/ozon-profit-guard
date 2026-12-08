"""YooKassa Payments API client (HTTP Basic, 54-FZ receipt)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import httpx

from src.core.exceptions import BillingError

YOOKASSA_API_BASE = "https://api.yookassa.ru/v3"


@dataclass(frozen=True, slots=True)
class PaymentAmount:
    value: Decimal
    currency: str = "RUB"


@dataclass(frozen=True, slots=True)
class CreatedPayment:
    id: str
    status: str
    confirmation_url: str
    amount_value: Decimal
    amount_currency: str
    metadata: dict[str, str]


@dataclass(frozen=True, slots=True)
class FetchedPayment:
    id: str
    status: str
    amount_value: Decimal
    amount_currency: str
    metadata: dict[str, str]


def build_receipt_item(
    *,
    description: str,
    quantity: str,
    amount_value: str,
    vat_code: int = 1,
    payment_subject: str = "service",
    payment_mode: str = "full_payment",
) -> dict[str, Any]:
    """54-FZ receipt item.

    vat_code=1 → НДС 20%; self-employed often uses 6 — caller decides.
    """
    return {
        "description": description,
        "quantity": quantity,
        "amount": {"value": amount_value, "currency": "RUB"},
        "vat_code": vat_code,
        "payment_subject": payment_subject,
        "payment_mode": payment_mode,
    }


class YookassaClient:
    """Minimal async YooKassa client with HTTP Basic auth."""

    def __init__(
        self,
        shop_id: str,
        secret_key: str,
        *,
        base_url: str = YOOKASSA_API_BASE,
        http: httpx.AsyncClient | None = None,
    ) -> None:
        if not shop_id or not secret_key:
            raise BillingError("YooKassa shop_id/secret_key are not configured")
        self._shop_id = shop_id
        self._secret_key = secret_key
        self._base_url = base_url.rstrip("/")
        self._owns_http = http is None
        self._http = http or httpx.AsyncClient(timeout=30.0)

    @property
    def _auth(self) -> tuple[str, str]:
        return (self._shop_id, self._secret_key)

    async def aclose(self) -> None:
        if self._owns_http:
            await self._http.aclose()

    async def __aenter__(self) -> YookassaClient:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()

    async def _request(self, method: str, path: str, json_body: dict[str, Any] | None) -> Any:
        url = f"{self._base_url}{path}"
        try:
            response = await self._http.request(
                method,
                url,
                json=json_body,
                auth=self._auth,
                headers={"Content-Type": "application/json"},
            )
        except httpx.HTTPError as exc:
            raise BillingError(f"YooKassa request failed: {exc}") from exc
        if response.status_code >= 400:
            raise BillingError(f"YooKassa API error {response.status_code}: {response.text[:300]}")
        return response.json()

    async def create_payment(
        self,
        *,
        amount_value: Decimal,
        plan_days: int,
        user_id: int,
        description: str,
        confirmation_url: str,
        receipt_vat_code: int = 1,
        idempotency_key: str | None = None,
    ) -> CreatedPayment:
        """Create a captured payment with 54-FZ receipt and metadata."""
        value = f"{amount_value:.2f}"
        body: dict[str, Any] = {
            "amount": {"value": value, "currency": "RUB"},
            "capture": True,
            "confirmation": {"type": "redirect", "return_url": confirmation_url},
            "description": description,
            "metadata": {
                "user_id": str(user_id),
                "plan_days": str(plan_days),
            },
            "receipt": {
                "customer": None,
                "items": [
                    build_receipt_item(
                        description=description,
                        quantity="1.00",
                        amount_value=value,
                        vat_code=receipt_vat_code,
                    )
                ],
            },
        }
        # YooKassa rejects customer:null — drop it (self-employed often needs no customer)
        body["receipt"].pop("customer", None)

        # Unique key by default → retry within the day creates a NEW payment
        # (YooKassa reuses the same payment only for the same Idempotency-Key).
        headers = {"Idempotency-Key": idempotency_key or str(uuid.uuid4())}

        url = f"{self._base_url}/payments"
        try:
            response = await self._http.post(
                url,
                json=body,
                auth=self._auth,
                headers={"Content-Type": "application/json", **headers},
            )
        except httpx.HTTPError as exc:
            raise BillingError(f"YooKassa create_payment failed: {exc}") from exc
        if response.status_code >= 400:
            raise BillingError(
                f"YooKassa create_payment error {response.status_code}: {response.text[:300]}"
            )
        data = response.json()
        confirmation = data.get("confirmation") or {}
        amount = data.get("amount") or {}
        meta_raw = data.get("metadata") or {}
        meta = {str(k): str(v) for k, v in meta_raw.items()}
        return CreatedPayment(
            id=str(data.get("id", "")),
            status=str(data.get("status", "")),
            confirmation_url=str(confirmation.get("confirmation_url", "")),
            amount_value=Decimal(str(amount.get("value", "0"))),
            amount_currency=str(amount.get("currency", "RUB")),
            metadata=meta,
        )

    async def get_payment(self, payment_id: str) -> FetchedPayment:
        """Fetch payment status from YooKassa (authoritative for webhooks)."""
        data = await self._request("GET", f"/payments/{payment_id}", None)
        amount = data.get("amount") or {}
        meta_raw = data.get("metadata") or {}
        meta = {str(k): str(v) for k, v in meta_raw.items()}
        return FetchedPayment(
            id=str(data.get("id", payment_id)),
            status=str(data.get("status", "")),
            amount_value=Decimal(str(amount.get("value", "0"))),
            amount_currency=str(amount.get("currency", "RUB")),
            metadata=meta,
        )
