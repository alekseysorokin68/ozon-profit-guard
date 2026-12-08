"""APScheduler jobs: nightly Ozon sync (05:00 MSK) + digest (09:00 local)."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from aiogram import Bot
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from src.config import Settings
from src.db.models import DailySkuMetric, OzonAccount, SentAlert, User
from src.services.alert_engine import (
    AlertContext,
    AlertType,
    evaluate_alerts,
    filter_allowed,
)
from src.services.digest_service import (
    DigestTotals,
    MarginDropPayload,
    NegativeAlertPayload,
    format_digest,
    format_margin_drop_alert,
    format_negative_alert,
)
from src.services.sync_service import sync_all_active

MSK = ZoneInfo("Europe/Moscow")


def build_scheduler(
    session_factory: async_sessionmaker[AsyncSession],
    bot: Bot,
    settings: Settings,
) -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler(timezone=MSK)

    @scheduler.scheduled_job(  # type: ignore[untyped-decorator]
        CronTrigger(hour=settings.sync_hour_msk, minute=0, timezone=MSK)
    )
    async def job_nightly_sync() -> None:
        async with session_factory() as session:
            await sync_all_active(session)

    @scheduler.scheduled_job(CronTrigger(minute=0, timezone=MSK))  # type: ignore[untyped-decorator]
    async def job_digest_tick() -> None:
        await send_due_digests(session_factory, bot, settings)

    return scheduler


async def send_due_digests(
    session_factory: async_sessionmaker[AsyncSession],
    bot: Bot,
    settings: Settings,
) -> None:
    """Send digests+alerts to users whose local hour == DIGEST_HOUR_LOCAL."""
    now_utc = datetime.now(UTC)
    async with session_factory() as session:
        result = await session.execute(
            select(User)
            .options(selectinload(User.accounts))
            .where(
                (User.trial_until > now_utc)
                | (User.subscription_until.is_not(None) & (User.subscription_until > now_utc))
            )
        )
        users = list(result.scalars().unique())

        for user in users:
            try:
                tz = ZoneInfo(user.timezone)
            except Exception:  # noqa: BLE001 — invalid TZ → default MSK
                tz = MSK
            local_now = now_utc.astimezone(tz)
            if local_now.hour != settings.digest_hour_local:
                continue

            yesterday = (local_now - timedelta(days=1)).date()
            for account in user.accounts:
                if not account.is_valid:
                    continue
                text = await build_account_digest(session, account, yesterday)
                if text is None:
                    continue
                try:
                    await bot.send_message(user.telegram_id, text)
                except Exception:  # noqa: BLE001 — blocked bot etc.
                    continue
                await send_account_alerts(session, bot, user, account, yesterday)
        await session.commit()


async def build_account_digest(
    session: AsyncSession,
    account: OzonAccount,
    day: date,
) -> str | None:
    result = await session.execute(
        select(DailySkuMetric)
        .where(DailySkuMetric.account_id == account.id, DailySkuMetric.date == day)
        .options(selectinload(DailySkuMetric.product))
    )
    metrics = list(result.scalars().unique())
    if not metrics:
        return None
    if not any(m.units_sold > 0 or m.gross_revenue != 0 for m in metrics):
        return None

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
        (m.product.name if m.product else str(m.product_id), m.net_profit, m.margin_percent)
        for m in top
    )

    totals = DigestTotals(
        day=day,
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
    return format_digest(totals)


async def send_account_alerts(
    session: AsyncSession,
    bot: Bot,
    user: User,
    account: OzonAccount,
    day: date,
) -> None:
    result = await session.execute(
        select(DailySkuMetric)
        .where(DailySkuMetric.account_id == account.id, DailySkuMetric.date == day)
        .options(selectinload(DailySkuMetric.product))
    )
    metrics = list(result.scalars().unique())
    if not metrics:
        return

    prior_start = day - timedelta(days=7)
    prior_end = day - timedelta(days=1)
    prior_result = await session.execute(
        select(DailySkuMetric).where(
            DailySkuMetric.account_id == account.id,
            DailySkuMetric.date >= prior_start,
            DailySkuMetric.date <= prior_end,
        )
    )
    prior_by_product: dict[int, list[Decimal]] = {}
    for m in prior_result.scalars():
        prior_by_product.setdefault(m.product_id, []).append(m.margin_percent)

    cutoff = datetime.now(UTC) - timedelta(hours=72)
    sent_result = await session.execute(
        select(SentAlert).where(
            SentAlert.account_id == account.id,
            SentAlert.sent_at >= cutoff,
        )
    )
    recent: dict[tuple[int, AlertType], datetime] = {}
    for sa in sent_result.scalars():
        recent[(sa.product_id, sa.alert_type)] = sa.sent_at

    for m in metrics:
        product = m.product
        if product is None:
            continue
        prior_margins = prior_by_product.get(product.id, [])
        avg = (
            sum(prior_margins, Decimal("0")) / Decimal(len(prior_margins))
            if prior_margins
            else None
        )
        ctx = AlertContext(
            product_id=product.id,
            account_id=account.id,
            units_sold=m.units_sold,
            net_profit=m.net_profit,
            margin_percent=m.margin_percent,
            missing_cogs=m.missing_cogs,
            min_margin_threshold=product.min_margin_threshold,
            avg_margin_7d=avg,
        )
        allowed = filter_allowed(evaluate_alerts(ctx), recent, datetime.now(UTC))
        for decision in allowed:
            now = datetime.now(UTC)
            if decision.alert_type == "NEGATIVE_MARGIN":
                payload = NegativeAlertPayload(
                    store_name=account.name,
                    product_name=product.name,
                    offer_id=product.offer_id,
                    units_sold=m.units_sold,
                    revenue=m.gross_revenue,
                    net_profit=m.net_profit,
                    margin_percent=m.margin_percent,
                    units_returned=m.units_returned,
                )
                text = format_negative_alert(payload)
            else:
                if avg is None:
                    continue
                text = format_margin_drop_alert(
                    MarginDropPayload(
                        store_name=account.name,
                        product_name=product.name,
                        offer_id=product.offer_id,
                        margin_percent=m.margin_percent,
                        avg_margin_7d=avg,
                        min_margin_threshold=product.min_margin_threshold,
                    )
                )
            try:
                await bot.send_message(user.telegram_id, text)
            except Exception:  # noqa: BLE001
                continue
            session.add(
                SentAlert(
                    account_id=account.id,
                    product_id=product.id,
                    alert_type=decision.alert_type,
                    sent_at=now,
                )
            )
            recent[(product.id, decision.alert_type)] = now


@asynccontextmanager
async def lifespan_scheduler(
    session_factory: async_sessionmaker[AsyncSession],
    bot: Bot,
    settings: Settings,
) -> AsyncIterator[AsyncIOScheduler]:
    scheduler = build_scheduler(session_factory, bot, settings)
    scheduler.start()
    try:
        yield scheduler
    finally:
        scheduler.shutdown(wait=False)
