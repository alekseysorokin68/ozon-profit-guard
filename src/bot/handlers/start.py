from datetime import UTC, datetime, timedelta

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import CallbackQuery, Message
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.bot.keyboards import demo_or_connect_kb, main_menu_kb
from src.db.models import User

router = Router(name="start")

TRIAL_DAYS = 7

WELCOME_TEXT = (
    "🛡 Ozon Profit Guard\n\n"
    "Я слежу за маржинальностью ваших товаров на Ozon: свожу выручку, "
    "удержания, налоги и себестоимость — и присылаю утренний дайджест "
    "и алерты, когда пора остановиться.\n\n"
    "Бесплатный триал — 7 дней, до 5 магазинов."
)


async def upsert_user(session: AsyncSession, tg_user_id: int, username: str | None) -> User:
    result = await session.execute(select(User).where(User.telegram_id == tg_user_id))
    user = result.scalar_one_or_none()
    now = datetime.now(UTC)
    if user is None:
        user = User(
            telegram_id=tg_user_id,
            username=username,
            timezone="Europe/Moscow",
            trial_until=now + timedelta(days=TRIAL_DAYS),
            created_at=now,
        )
        session.add(user)
    else:
        if username is not None:
            user.username = username
    await session.flush()
    return user


@router.message(CommandStart())
async def cmd_start(message: Message, session: AsyncSession) -> None:
    assert message.from_user is not None
    await upsert_user(
        session,
        message.from_user.id,
        message.from_user.username,
    )
    await session.commit()
    await message.answer(WELCOME_TEXT, reply_markup=demo_or_connect_kb())


@router.callback_query(F.data == "menu")
async def cb_menu(callback: CallbackQuery) -> None:
    assert callback.message is not None
    await callback.message.answer("Главное меню:", reply_markup=main_menu_kb())
    await callback.answer()


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    await message.answer(
        "Команды:\n"
        "/start — регистрация и меню\n"
        "/demo — демо-отчёт без API-ключей\n"
        "/help — эта справка"
    )
