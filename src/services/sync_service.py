"""Nightly sync: Ozon catalog + finance → margin → UPSERT daily_sku_metrics.

Rolling window: today-5 .. today-1 (Ozon delays logistics/returns 1–4 days).
"""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import structlog
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import get_settings
from src.core.exceptions import OzonAuthError
from src.core.security import ApiKeyCipher
from src.db.models import DailySkuMetric, OzonAccount, Product, User
from src.integrations.ozon.client import OzonClient
from src.integrations.ozon.mapper import ProductDraft, SkuDayAgg, aggregate_transactions
from src.services.margin_engine import SkuDayInput, calculate_sku_day

ROLLING_WINDOW_DAYS = 5
logger = structlog.get_logger(__name__)


def rolling_window_days(today: date | None = None) -> list[date]:
    """[today-5, today-4, ..., today-1] — inclusive."""
    base = today or datetime.now(UTC).date()
    return [base - timedelta(days=i) for i in range(ROLLING_WINDOW_DAYS, 0, -1)]


async def _load_products_by_sku(session: AsyncSession, account_id: int) -> dict[int, Product]:
    result = await session.execute(select(Product).where(Product.account_id == account_id))
    return {p.sku: p for p in result.scalars()}


async def upsert_products(
    session: AsyncSession,
    account_id: int,
    drafts: list[ProductDraft],
) -> None:
    """UPSERT full catalog so new seller SKUs appear before metrics mapping."""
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


async def _upsert_metric(
    session: AsyncSession,
    *,
    account_id: int,
    product_id: int,
    day: date,
    agg: SkuDayAgg,
    tax_rate: Decimal,
    cost_price: Decimal | None,
) -> None:
    inp = SkuDayInput(
        units_sold=agg.units_sold,
        units_returned=agg.units_returned,
        sales_sum=agg.sales_sum,
        returns_sum=agg.returns_sum,
        commission=agg.commission,
        logistics=agg.logistics,
        acquiring=agg.acquiring,
        other=agg.other,
        ad=agg.ad,
        tax_rate=tax_rate,
        cost_price=cost_price,
    )
    result = calculate_sku_day(inp)
    acquiring_other = agg.acquiring + agg.other

    # units_sold stores gross sold units; units_returned is a separate column
    # (net_units is derived: units_sold - units_returned).
    stmt = (
        pg_insert(DailySkuMetric)
        .values(
            account_id=account_id,
            product_id=product_id,
            date=day,
            units_sold=agg.units_sold,
            units_returned=agg.units_returned,
            gross_revenue=result.gross_revenue,
            ozon_commission=agg.commission,
            logistics_cost=agg.logistics,
            acquiring_and_other=acquiring_other,
            ad_spend=agg.ad,
            total_cogs=result.total_cogs,
            tax_amount=result.tax,
            net_profit=result.net_profit,
            margin_percent=result.margin_percent,
            missing_cogs=result.missing_cogs,
        )
        .on_conflict_do_update(
            constraint="uq_daily_sku_metrics_account_product_date",
            set_={
                "units_sold": agg.units_sold,
                "units_returned": agg.units_returned,
                "gross_revenue": result.gross_revenue,
                "ozon_commission": agg.commission,
                "logistics_cost": agg.logistics,
                "acquiring_and_other": acquiring_other,
                "ad_spend": agg.ad,
                "total_cogs": result.total_cogs,
                "tax_amount": result.tax,
                "net_profit": result.net_profit,
                "margin_percent": result.margin_percent,
                "missing_cogs": result.missing_cogs,
            },
        )
    )
    await session.execute(stmt)


async def sync_account(
    session: AsyncSession,
    account: OzonAccount,
    *,
    today: date | None = None,
) -> int:
    """Sync one account: refresh catalog, then finance window → UPSERT metrics.

    On OzonAuthError sets ``account.is_valid = False`` and re-raises.
    """
    settings = get_settings()
    cipher = ApiKeyCipher(settings.fernet_key)
    api_key = cipher.decrypt(account.encrypted_api_key)
    days = rolling_window_days(today)

    upserted = 0
    try:
        async with OzonClient(settings.ozon_api_base, account.client_id, api_key) as client:
            # 1) Refresh full catalog first so new SKUs land in products
            drafts = await client.sync_products()
            await upsert_products(session, account.id, drafts)
            await session.flush()

            # 2) Load products after catalog refresh
            products = await _load_products_by_sku(session, account.id)

            # 3) Fetch finance transactions for the rolling window
            date_from = datetime.combine(days[0], datetime.min.time(), tzinfo=UTC)
            date_to = datetime.combine(
                days[-1], datetime.max.time().replace(microsecond=0), tzinfo=UTC
            )
            operations = await client.fetch_transactions(date_from, date_to)
    except OzonAuthError:
        account.is_valid = False
        await session.flush()
        raise

    tax_rate = account.tax_rate

    for day in days:
        day_ops = [
            op
            for op in operations
            if (op.operation_date is not None and op.operation_date.date() == day)
            or (
                op.operation_date is None
                and op.accrual_date is not None
                and op.accrual_date.date() == day
            )
        ]
        if not day_ops:
            continue
        aggs = aggregate_transactions(day_ops, day)
        for sku, agg in aggs.items():
            product = products.get(sku)
            if product is None:
                continue
            product_tax = (
                product.custom_tax_rate if product.custom_tax_rate is not None else tax_rate
            )
            await _upsert_metric(
                session,
                account_id=account.id,
                product_id=product.id,
                day=day,
                agg=agg,
                tax_rate=product_tax,
                cost_price=product.cost_price,
            )
            upserted += 1

    account.last_sync_at = datetime.now(UTC)
    await session.flush()
    return upserted


async def sync_all_active(session: AsyncSession) -> int:
    """Sync every valid active account; one failure must not stop the rest.

    Commits per account. Catches all exceptions (except CancelledError) with
    structlog so a single broken store never kills nightly sync.
    """
    now = datetime.now(UTC)
    result = await session.execute(
        select(OzonAccount)
        .join(User, User.id == OzonAccount.user_id)
        .where(OzonAccount.is_valid.is_(True))
        .where(
            (User.trial_until > now)
            | (User.subscription_until.is_not(None) & (User.subscription_until > now))
        )
    )
    accounts = list(result.scalars())
    total = 0
    for account in accounts:
        try:
            total += await sync_account(session, account)
            await session.commit()
        except OzonAuthError:
            await session.rollback()
            logger.warning(
                "sync_auth_failed",
                account_id=account.id,
                account_name=account.name,
            )
        except Exception:
            await session.rollback()
            logger.exception(
                "sync_account_failed",
                account_id=account.id,
                account_name=account.name,
            )
    return total


async def set_account_invalid(session: AsyncSession, account_id: int) -> None:
    await session.execute(
        update(OzonAccount).where(OzonAccount.id == account_id).values(is_valid=False)
    )
