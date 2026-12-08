from aiogram import F, Router
from aiogram.types import CallbackQuery, Message

from src.bot.keyboards import demo_actions_kb, demo_or_connect_kb
from src.services.digest_service import format_demo_alert, format_demo_digest

router = Router(name="demo")


@router.callback_query(F.data == "demo:show")
async def cb_demo(callback: CallbackQuery) -> None:
    target = callback.message
    if target is None:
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
    """Phase 2 will attach a real .xlsx sample; stub text for now."""
    text = (
        "📥 Пример Excel-файла появится на Фазе 2.\n"
        "Структура: лист COGS, колонки SKU / Артикул / Название / "
        "Цена / Себестоимость / Порог маржи."
    )
    if callback.message is not None:
        await callback.message.answer(text, reply_markup=demo_or_connect_kb())
    await callback.answer()


@router.callback_query(F.data == "onboarding:start")
async def cb_onboarding_stub(callback: CallbackQuery) -> None:
    """Full FSM lands in Phase 2; acknowledge for now."""
    text = (
        "🚀 Подключение магазина — на Фазе 2:\n"
        "имя → Client-ID → Api-Key (сообщение удалится) → проверка → налог → Excel."
    )
    if callback.message is not None:
        await callback.message.answer(text, reply_markup=demo_or_connect_kb())
    await callback.answer()
