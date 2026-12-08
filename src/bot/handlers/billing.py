"""💳 Подписка: status, plan purchase links."""

from datetime import UTC, datetime

from aiogram import F, Router
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import get_settings
from src.db.models import Payment, User
from src.integrations.yookassa.client import YookassaClient
from src.services.billing_service import (
    PLAN_AMOUNT,
    PLAN_DAYS,
    PLAN_LABEL,
    PlanId,
    SubscriptionState,
    format_subscription_until,
    is_active,
)

router = Router(name="billing")


def plans_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text=PLAN_LABEL["basic"], callback_data="pay:basic"))
    builder.row(InlineKeyboardButton(text=PLAN_LABEL["annual"], callback_data="pay:annual"))
    builder.row(InlineKeyboardButton(text="← Меню", callback_data="menu"))
    return builder.as_markup()


async def _load_user(session: AsyncSession, telegram_id: int) -> User | None:
    result = await session.execute(select(User).where(User.telegram_id == telegram_id))
    return result.scalar_one_or_none()


def _status_text(user: User) -> str:
    now = datetime.now(UTC)
    state = SubscriptionState(
        trial_until=user.trial_until,
        subscription_until=user.subscription_until,
    )
    lines = ["💳 Подписка\n"]
    if user.subscription_until is not None:
        paid_ok = user.subscription_until > now
        lines.append(
            f"Подписка до: {format_subscription_until(user.subscription_until)} "
            f"{'✅' if paid_ok else '❌'}"
        )
    if user.trial_until is not None:
        trial_ok = user.trial_until > now
        lines.append(
            f"Триал до: {format_subscription_until(user.trial_until)} {'✅' if trial_ok else '❌'}"
        )
    if is_active(state, now):
        lines.append("\nТарифы:")
    else:
        lines.append("\n⚠️ Доступ истёк. Продлите, чтобы вернуть синхронизацию.")
    return "\n".join(lines)


async def _reply(
    event: Message | CallbackQuery,
    text: str,
    reply_markup: InlineKeyboardMarkup | None = None,
) -> None:
    if isinstance(event, CallbackQuery):
        target = event.message
        if isinstance(target, Message):
            await target.answer(text, reply_markup=reply_markup)
        await event.answer()
    else:
        await event.answer(text, reply_markup=reply_markup)


@router.message(F.text == "/subscription")
@router.callback_query(F.data == "subscription:show")
async def cmd_subscription(event: Message | CallbackQuery, session: AsyncSession) -> None:
    if event.from_user is None:
        if isinstance(event, CallbackQuery):
            await event.answer()
        return
    user = await _load_user(session, event.from_user.id)
    if user is None:
        await _reply(event, "Сначала /start.")
        return
    await _reply(event, _status_text(user), plans_kb())


@router.callback_query(F.data.startswith("pay:"))
async def cb_create_payment(callback: CallbackQuery, session: AsyncSession) -> None:
    plan_raw = (callback.data or "").removeprefix("pay:")
    if plan_raw not in ("basic", "annual"):
        await callback.answer("Неизвестный тариф", show_alert=True)
        return
    plan: PlanId = "basic" if plan_raw == "basic" else "annual"
    if callback.from_user is None:
        await callback.answer()
        return

    user = await _load_user(session, callback.from_user.id)
    if user is None:
        await callback.answer("Сначала /start", show_alert=True)
        return

    settings = get_settings()
    if not settings.yookassa_shop_id or not settings.yookassa_secret_key:
        await callback.answer("Оплата временно недоступна", show_alert=True)
        return

    amount = PLAN_AMOUNT[plan]
    days = PLAN_DAYS[plan]
    description = f"Ozon Profit Guard — {PLAN_LABEL[plan]}"

    try:
        async with YookassaClient(
            settings.yookassa_shop_id, settings.yookassa_secret_key
        ) as client:
            created = await client.create_payment(
                amount_value=amount,
                plan_days=days,
                user_id=user.id,
                description=description,
                confirmation_url=settings.yookassa_webhook_url or "https://t.me/",
                idempotency_key=f"opg-user{user.id}-{plan}-{int(user.created_at.timestamp())}",
            )
    except Exception:  # noqa: BLE001
        await callback.answer("Не удалось создать платёж", show_alert=True)
        return

    existing = await session.execute(
        select(Payment).where(Payment.yookassa_payment_id == created.id)
    )
    if existing.scalar_one_or_none() is None:
        session.add(
            Payment(
                user_id=user.id,
                yookassa_payment_id=created.id,
                amount=created.amount_value,
                plan_days=days,
                status="pending",
            )
        )
        await session.commit()

    await _reply(callback, "Перейдите по ссылке для оплаты:\n" + created.confirmation_url)
