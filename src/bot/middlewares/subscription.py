"""Block paid-only actions when trial AND subscription are expired.

Whitelist always available (AGENT_SPEC §6.7 / plan 5.4):
- /start, /demo, /subscription, /report, /help
- last saved report view (callback report:*)
- account deletion (callbacks acc:del*, accounts:list)
"""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.db.models import User
from src.services.billing_service import SubscriptionState, is_active

_WHITELIST_COMMANDS = frozenset(
    {
        "/start",
        "/help",
        "/demo",
        "/subscription",
        "/report",
    }
)

_WHITELIST_CALLBACK_PREFIXES = (
    "subscription:",
    "pay:",
    "report:",
    "acc:del",
    "accounts:list",
    "demo:",
    "menu",
)

_ALWAYS_ALLOWED_CALLBACKS = frozenset(
    {
        "menu",
        "accounts:list",
        "subscription:show",
        "demo:show",
        "demo:excel",
    }
)


def callback_allowed(data: str | None) -> bool:
    if not data:
        return False
    if data in _ALWAYS_ALLOWED_CALLBACKS:
        return True
    return any(data.startswith(prefix) for prefix in _WHITELIST_CALLBACK_PREFIXES)


def message_allowed(text: str | None, *, has_document: bool = False) -> bool:
    """Documents (excel) are paid-only; commands checked against whitelist."""
    if has_document:
        return False
    if not text:
        return False
    first = text.strip().split()[0].lower() if text.strip() else ""
    return first in _WHITELIST_COMMANDS


async def user_is_active(session: AsyncSession, telegram_id: int, now: datetime) -> bool:
    result = await session.execute(select(User).where(User.telegram_id == telegram_id))
    user = result.scalar_one_or_none()
    if user is None:
        return True  # let /start create the user
    state = SubscriptionState(
        trial_until=user.trial_until,
        subscription_until=user.subscription_until,
    )
    return is_active(state, now)


class SubscriptionCheckMiddleware(BaseMiddleware):
    """Reject non-whitelisted updates when trial and subscription both expired."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        tg_user_id: int | None = None
        allowed = True

        if isinstance(event, Message):
            tg_user_id = event.from_user.id if event.from_user else None
            allowed = message_allowed(event.text, has_document=event.document is not None)
        elif isinstance(event, CallbackQuery):
            tg_user_id = event.from_user.id if event.from_user else None
            allowed = callback_allowed(event.data)
        else:
            return await handler(event, data)

        if tg_user_id is None or allowed:
            return await handler(event, data)

        async with self._session_factory() as session:
            if await user_is_active(session, tg_user_id, datetime.now(UTC)):
                return await handler(event, data)

        reply = (
            "🚫 Подписка истекла.\n"
            "Доступны: /start, /demo, /subscription, /report, удаление магазинов.\n"
            "Продлите: /subscription"
        )
        if isinstance(event, Message):
            await event.answer(reply)
        elif isinstance(event, CallbackQuery):
            if isinstance(event.message, Message):
                await event.message.answer(reply)
            await event.answer("Подписка истекла", show_alert=True)
        return None
