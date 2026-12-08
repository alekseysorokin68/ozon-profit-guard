from aiogram import F, Router
from aiogram.types import CallbackQuery, Message

from src.bot.keyboards import demo_actions_kb, demo_or_connect_kb
from src.services.digest_service import format_demo_alert, format_demo_digest

router = Router(name="demo")


@router.callback_query(F.data == "demo:show")
async def cb_demo(callback: CallbackQuery) -> None:
    target = callback.message
    if not isinstance(target, Message):
        await callback.answer()
        return
    await target.answer(format_demo_digest())
    await target.answer(format_demo_alert(), reply_markup=demo_actions_kb())
    await callback.answer()


@router.message(F.text.casefold() == "/demo")
async def cmd_demo(message: Message) -> None:
    await message.answer(format_demo_digest())
    await message.answer(format_demo_alert(), reply_markup=demo_actions_kb())


@router.callback_query(F.data == "demo:excel")
async def cb_demo_excel(callback: CallbackQuery) -> None:
    """Phase 2 delivers real template via onboarding; demo keeps a stub."""
    text = (
        "📥 Пример Excel-файла: подключите магазин — бот пришлёт актуальный "
        "шаблон COGS со всеми товарами каталога."
    )
    if isinstance(callback.message, Message):
        await callback.message.answer(text, reply_markup=demo_or_connect_kb())
    await callback.answer()
