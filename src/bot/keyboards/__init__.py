from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder


def main_menu_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="📊 Отчёт за вчера", callback_data="report:yesterday"),
        InlineKeyboardButton(text="📥 Excel (COGS)", callback_data="excel:request"),
    )
    builder.row(
        InlineKeyboardButton(text="🏪 Магазины", callback_data="accounts:list"),
        InlineKeyboardButton(text="💳 Подписка", callback_data="subscription:show"),
    )
    return builder.as_markup()


def demo_or_connect_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="🚀 Подключить магазин Ozon", callback_data="onboarding:start")
    )
    builder.row(
        InlineKeyboardButton(text="👀 Посмотреть демо (без ключа)", callback_data="demo:show")
    )
    return builder.as_markup()


def demo_actions_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="📥 Скачать пример Excel-файла", callback_data="demo:excel"),
        InlineKeyboardButton(text="🚀 Подключить свой Ozon", callback_data="onboarding:start"),
    )
    return builder.as_markup()
