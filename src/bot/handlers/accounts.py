"""🏪 Магазины: list, switch active, delete, add (limit 5)."""

from aiogram import F, Router
from aiogram.types import CallbackQuery, Message
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.bot.handlers.onboarding import MAX_ACCOUNTS
from src.bot.keyboards import accounts_list_kb, confirm_delete_kb
from src.db.models import OzonAccount, User

router = Router(name="accounts")


async def _load_user_by_tg(session: AsyncSession, telegram_id: int) -> User | None:
    result = await session.execute(select(User).where(User.telegram_id == telegram_id))
    return result.scalar_one_or_none()


async def _list_accounts(session: AsyncSession, user_id: int) -> list[OzonAccount]:
    result = await session.execute(
        select(OzonAccount).where(OzonAccount.user_id == user_id).order_by(OzonAccount.id)
    )
    return list(result.scalars())


async def _render_list(callback: CallbackQuery, session: AsyncSession) -> None:
    if callback.from_user is None:
        await callback.answer()
        return
    user = await _load_user_by_tg(session, callback.from_user.id)
    if user is None:
        await callback.answer("Сначала /start", show_alert=True)
        return
    accounts = await _list_accounts(session, user.id)
    if not accounts:
        text = "Магазинов пока нет. Подключите первый."
    else:
        lines = ["🏪 Ваши магазины:\n"]
        for acc in accounts:
            mark = "✅" if acc.id == user.active_account_id else "·"
            valid = "" if acc.is_valid else " ⚠️ ключ невалиден"
            lines.append(f"{mark} {acc.name} (Client-ID: {acc.client_id}){valid}")
        lines.append("\nНажмите, чтобы сделать магазин активным.")
        text = "\n".join(lines)

    kb = accounts_list_kb(
        [(a.id, a.name, a.id == user.active_account_id) for a in accounts],
        can_add=len(accounts) < MAX_ACCOUNTS,
    )
    target = callback.message
    if isinstance(target, Message):
        await target.answer(text, reply_markup=kb)
    await callback.answer()


@router.callback_query(F.data == "accounts:list")
async def cb_accounts_list(callback: CallbackQuery, session: AsyncSession) -> None:
    await _render_list(callback, session)


@router.callback_query(F.data.startswith("acc:sw:"))
async def cb_switch(callback: CallbackQuery, session: AsyncSession) -> None:
    raw = (callback.data or "").removeprefix("acc:sw:")
    if not raw.isdigit() or callback.from_user is None:
        await callback.answer()
        return
    account_id = int(raw)
    user = await _load_user_by_tg(session, callback.from_user.id)
    if user is None:
        await callback.answer("Сначала /start", show_alert=True)
        return
    account = await session.get(OzonAccount, account_id)
    if account is None or account.user_id != user.id:
        await callback.answer("Магазин не найден", show_alert=True)
        return
    await session.execute(
        update(User).where(User.id == user.id).values(active_account_id=account_id)
    )
    await session.commit()
    await _render_list(callback, session)


@router.callback_query(F.data.startswith("acc:del:yes:"))
async def cb_delete_yes(callback: CallbackQuery, session: AsyncSession) -> None:
    raw = (callback.data or "").removeprefix("acc:del:yes:")
    if not raw.isdigit() or callback.from_user is None:
        await callback.answer()
        return
    account_id = int(raw)
    user = await _load_user_by_tg(session, callback.from_user.id)
    if user is None:
        await callback.answer("Сначала /start", show_alert=True)
        return
    account = await session.get(OzonAccount, account_id)
    if account is None or account.user_id != user.id:
        await callback.answer("Магазин не найден", show_alert=True)
        return

    await session.execute(delete(OzonAccount).where(OzonAccount.id == account_id))
    if user.active_account_id == account_id:
        await session.execute(update(User).where(User.id == user.id).values(active_account_id=None))
    await session.commit()
    await _render_list(callback, session)


@router.callback_query(F.data.startswith("acc:delask:"))
async def cb_delete_confirm(callback: CallbackQuery, session: AsyncSession) -> None:
    raw = (callback.data or "").removeprefix("acc:delask:")
    if not raw.isdigit() or callback.from_user is None:
        await callback.answer()
        return
    account_id = int(raw)
    user = await _load_user_by_tg(session, callback.from_user.id)
    if user is None:
        await callback.answer("Сначала /start", show_alert=True)
        return
    account = await session.get(OzonAccount, account_id)
    if account is None or account.user_id != user.id:
        await callback.answer("Магазин не найден", show_alert=True)
        return
    target = callback.message
    if isinstance(target, Message):
        await target.answer(
            f"Удалить магазин «{account.name}»? Данные товаров будут потеряны.",
            reply_markup=confirm_delete_kb(account_id),
        )
    await callback.answer()
