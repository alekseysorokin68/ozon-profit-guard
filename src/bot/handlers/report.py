"""📊 Отчёт за вчера — digest for active account."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import Message
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.db.models import DailySkuMetric, OzonAccount, User
from src.services.digest_service import DigestTotals, format_digest

router = Router(name="report")


@router.message(Command("report"))
@router.message(F.text == "📊 Отчёт за вчера")
async def cmd_report(message: Message, session: AsyncSession) -> None:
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
        await message.answer("Сначала выберите магазин (🏪 Магазины).")
        return

    account = await session.get(OzonAccount, user.active_account_id)
    if account is None or account.user_id != user.id:
        await message.answer("Активный магазин не найден.")
        return

    yesterday = (datetime.now(UTC) - timedelta(days=1)).date()
    result = await session.execute(
        select(DailySkuMetric)
        .where(DailySkuMetric.account_id == account.id, DailySkuMetric.date == yesterday)
        .options(selectinload(DailySkuMetric.product))
    )
    metrics = list(result.scalars().unique())
    if not metrics:
        await message.answer(
            f"Нет данных за {yesterday.strftime('%d.%m.%Y')}. "
            "Данные появятся после ночной синхронизации."
        )
        return

    revenue = sum((m.gross_revenue for m in metrics), Decimal("0"))
    units = sum(m.units_sold for m in metrics)
    commission = sum((m.ozon_commission for m in metrics), Decimal("0"))
    logistics = sum((m.logistics_cost for m in metrics), Decimal("0"))
    acquiring = sum((m.acquiring_and_other for m in metrics), Decimal("0"))
    ad = sum((m.ad_spend for m in metrics), Decimal("0"))
    cogs = sum((m.total_cogs for m in metrics), Decimal("0"))
    tax = sum((m.tax_amount for m in metrics), Decimal("0"))
    net = sum((m.net_profit for m in metrics), Decimal("0"))
    missing = sum(1 for m in metrics if m.missing_cogs and m.units_sold > 0)

    top = sorted(metrics, key=lambda m: m.net_profit, reverse=True)[:3]
    top_products = tuple(
        (
            m.product.name if m.product else str(m.product_id),
            m.net_profit,
            m.margin_percent,
        )
        for m in top
    )

    totals = DigestTotals(
        day=yesterday,
        store_name=account.name,
        revenue=revenue,
        units=units,
        commission=commission,
        logistics=logistics,
        ad=ad,
        acquiring_other=acquiring,
        cogs=cogs,
        tax=tax,
        tax_rate=account.tax_rate,
        net_profit=net,
        missing_cogs_count=missing,
        top_products=top_products,
    )
    await message.answer(format_digest(totals))
