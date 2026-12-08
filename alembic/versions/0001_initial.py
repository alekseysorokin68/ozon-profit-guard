"""initial schema

Revision ID: 0001_initial
Revises:
Create Date: 2026-08-16

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0001_initial"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("telegram_id", sa.BigInteger(), nullable=False),
        sa.Column("username", sa.String(length=255), nullable=True),
        sa.Column(
            "timezone",
            sa.String(length=64),
            server_default="Europe/Moscow",
            nullable=False,
        ),
        sa.Column("active_account_id", sa.Integer(), nullable=True),
        sa.Column("trial_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("subscription_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("telegram_id", name="uq_users_telegram_id"),
    )
    op.create_index("ix_users_telegram_id", "users", ["telegram_id"])

    op.create_table(
        "ozon_accounts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("client_id", sa.String(length=64), nullable=False),
        sa.Column("encrypted_api_key", sa.String(length=512), nullable=False),
        sa.Column(
            "tax_rate",
            sa.Numeric(5, 2),
            server_default=sa.text("6.00"),
            nullable=False,
        ),
        sa.Column(
            "is_valid",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column("last_sync_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ozon_accounts_user_id", "ozon_accounts", ["user_id"])

    # users.active_account_id FK needs ozon_accounts to exist first (use_alter)
    with op.batch_alter_table("users") as batch_op:
        batch_op.create_foreign_key(
            "fk_users_active_account_id",
            "ozon_accounts",
            ["active_account_id"],
            ["id"],
            ondelete="SET NULL",
        )

    op.create_table(
        "products",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("account_id", sa.Integer(), nullable=False),
        sa.Column("ozon_product_id", sa.BigInteger(), nullable=False),
        sa.Column("sku", sa.BigInteger(), nullable=False),
        sa.Column("offer_id", sa.String(length=128), nullable=False),
        sa.Column("name", sa.String(length=512), nullable=False),
        sa.Column("current_price", sa.Numeric(12, 2), nullable=False),
        sa.Column("cost_price", sa.Numeric(12, 2), nullable=True),
        sa.Column("custom_tax_rate", sa.Numeric(5, 2), nullable=True),
        sa.Column(
            "min_margin_threshold",
            sa.Numeric(5, 2),
            server_default=sa.text("10.00"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["account_id"], ["ozon_accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("account_id", "sku", name="uq_products_account_sku"),
    )
    op.create_index("ix_products_sku", "products", ["sku"])

    op.create_table(
        "daily_sku_metrics",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("account_id", sa.Integer(), nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("units_sold", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "units_returned",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("gross_revenue", sa.Numeric(12, 2), nullable=False),
        sa.Column("ozon_commission", sa.Numeric(12, 2), nullable=False),
        sa.Column("logistics_cost", sa.Numeric(12, 2), nullable=False),
        sa.Column("acquiring_and_other", sa.Numeric(12, 2), nullable=False),
        sa.Column("ad_spend", sa.Numeric(12, 2), nullable=False),
        sa.Column("total_cogs", sa.Numeric(12, 2), nullable=False),
        sa.Column("tax_amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("net_profit", sa.Numeric(12, 2), nullable=False),
        sa.Column("margin_percent", sa.Numeric(6, 2), nullable=False),
        sa.Column(
            "missing_cogs",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["account_id"], ["ozon_accounts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "account_id",
            "product_id",
            "date",
            name="uq_daily_sku_metrics_account_product_date",
        ),
    )
    op.create_index("ix_daily_sku_metrics_date", "daily_sku_metrics", ["date"])

    op.create_table(
        "sent_alerts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("account_id", sa.Integer(), nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=False),
        sa.Column("alert_type", sa.String(length=32), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["account_id"], ["ozon_accounts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_sent_alerts_sent_at", "sent_alerts", ["sent_at"])

    op.create_table(
        "payments",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("yookassa_payment_id", sa.String(length=128), nullable=False),
        sa.Column("amount", sa.Numeric(10, 2), nullable=False),
        sa.Column("plan_days", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("yookassa_payment_id", name="uq_payments_yookassa_payment_id"),
    )
    op.create_index("ix_payments_user_id", "payments", ["user_id"])


def downgrade() -> None:
    op.drop_table("payments")
    op.drop_table("sent_alerts")
    op.drop_table("daily_sku_metrics")
    op.drop_table("products")
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_constraint("fk_users_active_account_id", type_="foreignkey")
    op.drop_table("ozon_accounts")
    op.drop_table("users")
