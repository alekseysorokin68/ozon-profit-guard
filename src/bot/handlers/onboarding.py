"""Ozon onboarding FSM: name → Client-ID → Api-Key → validate → tax → Excel."""

import asyncio
import tempfile
from decimal import Decimal, InvalidOperation
from pathlib import Path

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, FSInputFile, Message
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.bot.keyboards import excel_later_kb, main_menu_kb, skip_name_kb, tax_kb
from src.bot.states import OnboardingState
from src.config import get_settings
from src.core.exceptions import OzonAuthError
from src.core.security import ApiKeyCipher
from src.db.models import OzonAccount, Product, User
from src.integrations.ozon.client import OzonClient
from src.integrations.ozon.mapper import ProductDraft
from src.services.excel_service import CogsTemplateRow, generate_cogs_template_async

router = Router(name="onboarding")

MAX_ACCOUNTS = 5


async def _load_user(session: AsyncSession, telegram_id: int) -> User | None:
    result = await session.execute(select(User).where(User.telegram_id == telegram_id))
    return result.scalar_one_or_none()


async def _account_count(session: AsyncSession, user_id: int) -> int:
    result = await session.execute(
        select(func.count()).select_from(OzonAccount).where(OzonAccount.user_id == user_id)
    )
    return int(result.scalar_one())


async def _upsert_products(
    session: AsyncSession,
    account_id: int,
    drafts: list[ProductDraft],
) -> None:
    for draft in drafts:
        stmt = (
            pg_insert(Product)
            .values(
                account_id=account_id,
                ozon_product_id=draft.ozon_product_id,
                sku=draft.sku,
                offer_id=draft.offer_id,
                name=draft.name,
                current_price=draft.current_price,
            )
            .on_conflict_do_update(
                constraint="uq_products_account_sku",
                set_={
                    "ozon_product_id": draft.ozon_product_id,
                    "offer_id": draft.offer_id,
                    "name": draft.name,
                    "current_price": draft.current_price,
                },
            )
        )
        await session.execute(stmt)


async def _send_cogs_excel(
    message: Message,
    session: AsyncSession,
    account_id: int,
) -> None:
    result = await session.execute(
        select(Product).where(Product.account_id == account_id).order_by(Product.sku)
    )
    products = list(result.scalars())
    rows = [
        CogsTemplateRow(
            sku=p.sku,
            offer_id=p.offer_id,
            name=p.name,
            current_price=p.current_price,
            cost_price=p.cost_price,
            min_margin_threshold=p.min_margin_threshold,
        )
        for p in products
    ]
    data = await generate_cogs_template_async(rows)
    with tempfile.NamedTemporaryFile(delete=False, suffix=".xlsx") as tmp:
        tmp.write(data)
        tmp_path = Path(tmp.name)
    try:
        await message.answer_document(
            FSInputFile(str(tmp_path), filename="COGS.xlsx"),
            caption=(
                "Заполните колонку «Себестоимость, ₽» и пришлите файл обратно.\n"
                "Пустые ячейки не затирают текущие значения."
            ),
            reply_markup=excel_later_kb(),
        )
    finally:
        await asyncio.to_thread(tmp_path.unlink, missing_ok=True)


@router.callback_query(F.data == "onboarding:start")
async def cb_onboarding_start(
    callback: CallbackQuery,
    state: FSMContext,
    session: AsyncSession,
) -> None:
    if callback.from_user is None:
        await callback.answer()
        return
    user = await _load_user(session, callback.from_user.id)
    if user is None:
        await callback.answer("Сначала /start", show_alert=True)
        return
    count = await _account_count(session, user.id)
    if count >= MAX_ACCOUNTS:
        await callback.answer(f"Лимит магазинов — {MAX_ACCOUNTS}", show_alert=True)
        return
    await state.set_state(OnboardingState.name)
    await state.update_data(user_id=user.id, account_index=count + 1)
    text = (
        "🏪 Подключение магазина Ozon\n\nШаг 1/5. Введите название магазина (например, «Мой Ozon»)."
    )
    if isinstance(callback.message, Message):
        await callback.message.answer(text, reply_markup=skip_name_kb())
    await callback.answer()


@router.callback_query(OnboardingState.name, F.data == "ob:name:skip")
async def cb_skip_name(callback: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    index = int(data.get("account_index", 1))
    await state.update_data(name=f"Магазин #{index}")
    await state.set_state(OnboardingState.client_id)
    if isinstance(callback.message, Message):
        await callback.message.answer(
            "Шаг 2/5. Введите <b>Client-ID</b>\nЛК Ozon → Настройки → API-ключи."
        )
    await callback.answer()


@router.message(OnboardingState.name, F.text)
async def on_name(message: Message, state: FSMContext) -> None:
    name = (message.text or "").strip()[:255]
    if not name:
        await message.answer("Название не может быть пустым. Попробуйте ещё раз.")
        return
    await state.update_data(name=name)
    await state.set_state(OnboardingState.client_id)
    await message.answer("Шаг 2/5. Введите <b>Client-ID</b>\nЛК Ozon → Настройки → API-ключи.")


@router.message(OnboardingState.client_id, F.text)
async def on_client_id(message: Message, state: FSMContext) -> None:
    client_id = (message.text or "").strip()
    if not client_id.isdigit():
        await message.answer("Client-ID — числовое значение. Скопируйте его из ЛК Ozon.")
        return
    await state.update_data(client_id=client_id)
    await state.set_state(OnboardingState.api_key)
    await message.answer(
        "Шаг 3/5. Введите <b>Api-Key</b> с ролью «Финансы и аналитика» (только чтение).\n\n"
        "⚠️ Сообщение с ключом будет удалено сразу после отправки."
    )


@router.message(OnboardingState.api_key, F.text)
async def on_api_key(
    message: Message,
    state: FSMContext,
    session: AsyncSession,
) -> None:
    try:
        await message.delete()
    except Exception:  # noqa: BLE001 — Telegram may reject delete
        pass

    api_key = (message.text or "").strip()
    if not api_key:
        await message.answer("Ключ пуст. Отправьте Api-Key ещё раз.")
        return

    data = await state.get_data()
    client_id = str(data.get("client_id", ""))
    name = str(data.get("name", "Магазин"))
    user_id = int(data.get("user_id", 0))
    if user_id == 0 or not client_id:
        await message.answer("Состояние потеряно. Начните подключение через /start.")
        await state.clear()
        return

    settings = get_settings()
    async with OzonClient(settings.ozon_api_base, client_id, api_key) as client:
        try:
            await client.ping()
        except OzonAuthError:
            await message.answer(
                "❌ Ozon отклонил ключ (401/403).\n"
                "Проверьте права «Финансы и аналитика» и введите Api-Key заново."
            )
            await state.set_state(OnboardingState.api_key)
            return
        except Exception as exc:  # noqa: BLE001
            await message.answer(
                f"❌ Ошибка Ozon API: {exc}\nПроверьте Client-ID/Api-Key и повторите."
            )
            await state.set_state(OnboardingState.api_key)
            return

    cipher = ApiKeyCipher(settings.fernet_key)
    account = OzonAccount(
        user_id=user_id,
        name=name,
        client_id=client_id,
        encrypted_api_key=cipher.encrypt(api_key),
        tax_rate=Decimal("6.00"),
        is_valid=True,
    )
    session.add(account)
    await session.flush()

    owner = await session.get(User, user_id)
    if owner is not None:
        owner.active_account_id = account.id

    drafts: list[ProductDraft] = []
    sync_error: str | None = None
    async with OzonClient(settings.ozon_api_base, client_id, api_key) as client:
        try:
            drafts = await client.sync_products()
            await _upsert_products(session, account.id, drafts)
        except Exception as exc:  # noqa: BLE001
            sync_error = str(exc)

    await session.commit()
    await state.update_data(account_id=account.id)
    await state.set_state(OnboardingState.tax_rate)

    if sync_error is not None:
        await message.answer(f"✅ Магазин сохранён, но каталог не выгрузился: {sync_error}")
    else:
        await message.answer(f"✅ Магазин «{name}» подключён. Товаров в каталоге: {len(drafts)}.")
    await message.answer("Шаг 5/5. Выберите ставку налога:", reply_markup=tax_kb())


def _parse_tax_rate(raw: str) -> Decimal | None:
    try:
        value = Decimal(raw.replace(",", "."))
    except InvalidOperation:
        return None
    if value < 0 or value > 100:
        return None
    return value.quantize(Decimal("0.01"))


async def _finish_tax(
    message: Message,
    state: FSMContext,
    session: AsyncSession,
    rate: Decimal,
) -> None:
    data = await state.get_data()
    account_id = int(data.get("account_id", 0))
    if account_id == 0:
        await message.answer("Нет аккаунта. Начните /start заново.")
        await state.clear()
        return
    account = await session.get(OzonAccount, account_id)
    if account is None:
        await message.answer("Аккаунт не найден.")
        await state.clear()
        return
    account.tax_rate = rate
    await session.commit()
    await _send_cogs_excel(message, session, account.id)
    await state.clear()
    await message.answer("Главное меню:", reply_markup=main_menu_kb())


@router.callback_query(OnboardingState.tax_rate, F.data.startswith("tax:"))
async def on_tax_button(
    callback: CallbackQuery,
    state: FSMContext,
    session: AsyncSession,
) -> None:
    raw = (callback.data or "").removeprefix("tax:")
    if not isinstance(callback.message, Message):
        await callback.answer()
        return
    if raw == "custom":
        await callback.message.answer("Введите свой % (например, 7.5):")
        await callback.answer()
        return
    rate = _parse_tax_rate(raw)
    if rate is None:
        await callback.answer("Некорректная ставка", show_alert=True)
        return
    await _finish_tax(callback.message, state, session, rate)
    await callback.answer("Налог сохранён")


@router.message(OnboardingState.tax_rate, F.text)
async def on_tax_custom(
    message: Message,
    state: FSMContext,
    session: AsyncSession,
) -> None:
    rate = _parse_tax_rate((message.text or "").strip())
    if rate is None:
        await message.answer("Введите число от 0 до 100, например 7.5")
        return
    await _finish_tax(message, state, session, rate)
