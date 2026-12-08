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


def skip_name_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="⏭ Пропустить", callback_data="ob:name:skip"))
    return builder.as_markup()


def tax_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="УСН 6%", callback_data="tax:6"),
        InlineKeyboardButton(text="УСН 1% (льготный)", callback_data="tax:1"),
    )
    builder.row(
        InlineKeyboardButton(text="УСН 15%", callback_data="tax:15"),
        InlineKeyboardButton(text="Ввести свой %", callback_data="tax:custom"),
    )
    return builder.as_markup()


def accounts_list_kb(
    accounts: list[tuple[int, str, bool]],
    *,
    can_add: bool,
) -> InlineKeyboardMarkup:
    """accounts: list of (id, name, is_active)."""
    builder = InlineKeyboardBuilder()
    for account_id, name, is_active in accounts:
        mark = "✅ " if is_active else ""
        builder.row(
            InlineKeyboardButton(
                text=f"{mark}{name}",
                callback_data=f"acc:sw:{account_id}",
            ),
            InlineKeyboardButton(
                text="🗑",
                callback_data=f"acc:delask:{account_id}",
            ),
        )
    if can_add:
        builder.row(
            InlineKeyboardButton(text="➕ Добавить магазин", callback_data="onboarding:start")
        )
    builder.row(InlineKeyboardButton(text="← Меню", callback_data="menu"))
    return builder.as_markup()


def confirm_delete_kb(account_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="🗑 Удалить", callback_data=f"acc:del:yes:{account_id}"),
        InlineKeyboardButton(text="Отмена", callback_data="accounts:list"),
    )
    return builder.as_markup()


def excel_later_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="Заполню позже", callback_data="menu"))
    return builder.as_markup()
