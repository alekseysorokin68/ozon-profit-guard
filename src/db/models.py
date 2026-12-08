from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


def _utcnow() -> datetime:
    return datetime.now(tz=None)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("telegram_id", name="uq_users_telegram_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    telegram_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    username: Mapped[str | None] = mapped_column(String(255), nullable=True)
    timezone: Mapped[str] = mapped_column(
        String(64), nullable=False, server_default="Europe/Moscow"
    )
    active_account_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("ozon_accounts.id", ondelete="SET NULL", use_alter=True),
        nullable=True,
    )
    trial_until: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    subscription_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("now()"),
    )

    accounts: Mapped[list["OzonAccount"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
        foreign_keys="OzonAccount.user_id",
    )


class OzonAccount(Base):
    __tablename__ = "ozon_accounts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    client_id: Mapped[str] = mapped_column(String(64), nullable=False)
    encrypted_api_key: Mapped[str] = mapped_column(String(512), nullable=False)
    tax_rate: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, server_default=text("6.00")
    )
    is_valid: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("now()"),
    )

    user: Mapped[User] = relationship(back_populates="accounts", foreign_keys=[user_id])
    products: Mapped[list["Product"]] = relationship(
        back_populates="account",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint("account_id", "sku", name="uq_products_account_sku"),
        Index("ix_products_sku", "sku"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("ozon_accounts.id", ondelete="CASCADE"),
        nullable=False,
    )
    ozon_product_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sku: Mapped[int] = mapped_column(BigInteger, nullable=False)
    offer_id: Mapped[str] = mapped_column(String(128), nullable=False)
    name: Mapped[str] = mapped_column(String(512), nullable=False)
    current_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    cost_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    custom_tax_rate: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    min_margin_threshold: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, server_default=text("10.00")
    )

    account: Mapped[OzonAccount] = relationship(back_populates="products")
    daily_metrics: Mapped[list["DailySkuMetric"]] = relationship(
        back_populates="product",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class DailySkuMetric(Base):
    __tablename__ = "daily_sku_metrics"
    __table_args__ = (
        UniqueConstraint(
            "account_id", "product_id", "date", name="uq_daily_sku_metrics_account_product_date"
        ),
        Index("ix_daily_sku_metrics_date", "date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("ozon_accounts.id", ondelete="CASCADE"),
        nullable=False,
    )
    product_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("products.id", ondelete="CASCADE"),
        nullable=False,
    )
    date: Mapped[date] = mapped_column(Date, nullable=False)
    units_sold: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    units_returned: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    gross_revenue: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    ozon_commission: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    logistics_cost: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    acquiring_and_other: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    ad_spend: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    total_cogs: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    net_profit: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    margin_percent: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    missing_cogs: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )

    product: Mapped[Product] = relationship(back_populates="daily_metrics")


class SentAlert(Base):
    __tablename__ = "sent_alerts"
    __table_args__ = (Index("ix_sent_alerts_sent_at", "sent_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("ozon_accounts.id", ondelete="CASCADE"),
        nullable=False,
    )
    product_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("products.id", ondelete="CASCADE"),
        nullable=False,
    )
    alert_type: Mapped[Literal["NEGATIVE_MARGIN", "MARGIN_DROP"]] = mapped_column(
        String(32), nullable=False
    )
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Payment(Base):
    __tablename__ = "payments"
    __table_args__ = (
        UniqueConstraint("yookassa_payment_id", name="uq_payments_yookassa_payment_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    yookassa_payment_id: Mapped[str] = mapped_column(String(128), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    plan_days: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[Literal["pending", "succeeded", "canceled"]] = mapped_column(
        String(16), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("now()"),
    )
