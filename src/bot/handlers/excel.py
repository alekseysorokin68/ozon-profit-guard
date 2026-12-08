"""Document handler: upload edited COGS .xlsx anytime."""

from aiogram import F, Router
from aiogram.types import Message
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.exceptions import ExcelParseError
from src.db.models import OzonAccount, Product, User
from src.services.excel_service import format_parse_summary, parse_cogs_upload_async

router = Router(name="excel")

_XLSX_EXT = ".xlsx"
_XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _is_xlsx(message: Message) -> bool:
    doc = message.document
    if doc is None:
        return False
    name = (doc.file_name or "").lower()
    if name.endswith(_XLSX_EXT):
        return True
    return (doc.mime_type or "").lower() == _XLSX_MIME


async def _download_document(message: Message, file_id: str) -> bytes:
    bot = message.bot
    if bot is None:
        raise ExcelParseError("Bot is not available")
    file = await bot.get_file(file_id)
    if file.file_path is None:
        raise ExcelParseError("File path unavailable")
    buffer = await bot.download_file(file.file_path)
    if buffer is None:
        raise ExcelParseError("Download failed")
    getter = getattr(buffer, "getvalue", None)
    if callable(getter):
        raw = getter()
        if isinstance(raw, bytes):
            return raw
        if isinstance(raw, bytearray | memoryview):
            return bytes(raw)
    if isinstance(buffer, bytes):
        return buffer
    if isinstance(buffer, bytearray | memoryview):
        return bytes(buffer)
    raise ExcelParseError("Unsupported download buffer type")


@router.message(F.document)
async def on_xlsx_document(message: Message, session: AsyncSession) -> None:
    if not _is_xlsx(message):
        return
    if message.from_user is None:
        return

    user_result = await session.execute(
        select(User).where(User.telegram_id == message.from_user.id)
    )
    user = user_result.scalar_one_or_none()
    if user is None:
        await message.answer("Сначала /start.")
        return
    if user.active_account_id is None:
        await message.answer("Сначала подключите и выберите магазин (🏪 Магазины).")
        return

    account = await session.get(OzonAccount, user.active_account_id)
    if account is None or account.user_id != user.id:
        await message.answer("Активный магазин не найден. Откройте 🏪 Магазины.")
        return

    doc = message.document
    if doc is None:
        return

    try:
        file_bytes = await _download_document(message, doc.file_id)
    except ExcelParseError as exc:
        await message.answer(f"❌ {exc}")
        return

    products_result = await session.execute(select(Product).where(Product.account_id == account.id))
    products = list(products_result.scalars())
    known = {p.sku for p in products}

    try:
        summary = await parse_cogs_upload_async(file_bytes, known)
    except ExcelParseError as exc:
        await message.answer(f"❌ {exc}")
        return

    by_sku = {p.sku: p for p in products}
    for update in summary.updates:
        product = by_sku.get(update.sku)
        if product is None:
            continue
        if update.cost_price is not None:
            product.cost_price = update.cost_price
        if update.min_margin_threshold is not None:
            product.min_margin_threshold = update.min_margin_threshold

    await session.commit()
    await message.answer(format_parse_summary(summary))
