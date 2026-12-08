"""POST /webhooks/yookassa — verify via API, idempotent payment → subscription."""

from typing import Any

import structlog
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.config import Settings
from src.db.models import Payment, User
from src.integrations.yookassa.client import YookassaClient
from src.services.billing_service import (
    extend_subscription,
    extension_base_date,
    payment_success_message,
)

logger = structlog.get_logger(__name__)
router = APIRouter()


@router.post("/webhooks/yookassa")
async def yookassa_webhook(request: Request) -> JSONResponse:
    """YooKassa payment webhook.

    Never trusts the payload alone: re-fetches payment via YooKassa API
    and applies status transitions idempotently.
    """
    try:
        payload: dict[str, Any] = await request.json()
    except Exception:  # noqa: BLE001
        return JSONResponse(status_code=400, content={"error": "invalid json"})

    payment_id = str(payload.get("object", {}).get("id") or payload.get("payment_id") or "")
    if not payment_id:
        return JSONResponse(status_code=400, content={"error": "missing payment id"})

    settings: Settings = request.app.state.settings
    session_factory: async_sessionmaker[AsyncSession] = request.app.state.session_factory
    bot = getattr(request.app.state, "bot", None)

    if not settings.yookassa_shop_id or not settings.yookassa_secret_key:
        logger.warning("yookassa_webhook_unconfigured")
        return JSONResponse(status_code=503, content={"error": "billing not configured"})

    try:
        async with YookassaClient(
            settings.yookassa_shop_id, settings.yookassa_secret_key
        ) as client:
            verified = await client.get_payment(payment_id)
    except Exception as exc:  # noqa: BLE001
        logger.exception("yookassa_verify_failed", payment_id=payment_id, error=str(exc))
        return JSONResponse(status_code=502, content={"error": "verify failed"})

    if verified.id != payment_id:
        return JSONResponse(status_code=400, content={"error": "payment id mismatch"})

    status = verified.status.lower()
    if status not in {"succeeded", "canceled"}:
        # pending / waiting_for_capture — nothing to do yet
        return JSONResponse(status_code=200, content={"status": status})

    async with session_factory() as session:
        # SELECT ... FOR UPDATE: serialize concurrent webhooks for the same payment
        result = await session.execute(
            select(Payment).where(Payment.yookassa_payment_id == payment_id).with_for_update()
        )
        payment = result.scalar_one_or_none()
        if payment is None:
            # Payment row missing — try metadata from API
            user_id_raw = verified.metadata.get("user_id")
            plan_days_raw = verified.metadata.get("plan_days")
            if not user_id_raw or not plan_days_raw:
                logger.warning("yookassa_unknown_payment", payment_id=payment_id)
                return JSONResponse(status_code=404, content={"error": "unknown payment"})
            payment = Payment(
                user_id=int(user_id_raw),
                yookassa_payment_id=payment_id,
                amount=verified.amount_value,
                plan_days=int(plan_days_raw),
                status="pending",
            )
            session.add(payment)
            await session.flush()

        # Idempotent: already terminal → OK, no double extend
        if payment.status == "succeeded":
            await session.commit()
            return JSONResponse(status_code=200, content={"status": "already_succeeded"})
        if payment.status == "canceled":
            await session.commit()
            return JSONResponse(status_code=200, content={"status": "already_canceled"})

        # pending → terminal
        payment.status = "succeeded" if status == "succeeded" else "canceled"
        if payment.status != "succeeded":
            await session.commit()
            return JSONResponse(status_code=200, content={"status": "canceled"})

        user_result = await session.execute(
            select(User).where(User.id == payment.user_id).with_for_update()
        )
        user = user_result.scalar_one_or_none()
        if user is None:
            await session.commit()
            return JSONResponse(status_code=404, content={"error": "user not found"})

        # Keep trial remainder: base = max(paid end, trial end)
        base_end = extension_base_date(user.subscription_until, user.trial_until)
        user.subscription_until = extend_subscription(base_end, payment.plan_days)
        await session.commit()

        until = user.subscription_until
        if bot is not None and until is not None:
            try:
                await bot.send_message(user.telegram_id, payment_success_message(until))
            except Exception:  # noqa: BLE001 — user blocked bot
                logger.warning("notify_payment_failed", user_id=user.id)

        logger.info(
            "payment_succeeded",
            payment_id=payment_id,
            user_id=user.id,
            plan_days=payment.plan_days,
        )
        return JSONResponse(status_code=200, content={"status": "succeeded"})
