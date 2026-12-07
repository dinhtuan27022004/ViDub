"""Bảng payment_events: mọi giao dịch tiền vào SePay báo về, kể cả giao dịch chưa cộng được credit (docs/adr/1029).

Quản trị viên đối soát ở trang Credit và giao dịch (tab Tiền vào ngân hàng) và đánh dấu đã xử lý (resolved_at,
resolved_by). UNIQUE(provider, event_id) để SePay gửi lại cùng giao dịch không bị xử lý hai lần.

Revision ID: 0011_payment_events
Revises: 0010_sepay_provider
Create Date: 2026-12-05
"""

from __future__ import annotations

import re
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import context, op

revision: str = "0011_payment_events"
down_revision: str | Sequence[str] | None = "0010_sepay_provider"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TS = sa.DateTime(timezone=True)


def _app_role() -> str:
    role = context.config.attributes.get("app_db_role", "dub_app")
    if not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", role):
        raise ValueError(f"Tên role ứng dụng không hợp lệ: {role!r}")
    return role


def _sql_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def upgrade() -> None:
    op.create_table(
        "payment_events",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("event_id", sa.Text(), nullable=False),
        sa.Column("order_id", sa.Text(), nullable=True),
        sa.Column("amount_vnd", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=True),
        sa.Column("reference_code", sa.Text(), nullable=True),
        sa.Column("account_number", sa.Text(), nullable=True),
        sa.Column("transferred_at", TS, nullable=True),
        sa.Column("result", sa.Text(), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("resolved_at", TS, nullable=True),
        sa.Column("resolved_by", sa.Text(), nullable=True),
        sa.Column("created_at", TS, server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payment_events")),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], name=op.f("fk_payment_events_order_id_orders")),
        sa.ForeignKeyConstraint(
            ["resolved_by"], ["users.id"], name=op.f("fk_payment_events_resolved_by_users")
        ),
        sa.UniqueConstraint("provider", "event_id", name=op.f("uq_payment_events_provider_event_id")),
        sa.CheckConstraint(
            "provider IN ('simulated', 'sandbox', 'sepay')", name=op.f("ck_payment_events_provider")
        ),
        sa.CheckConstraint(
            "result IN ('credited', 'already_paid', 'underpaid', 'no_code', 'unknown_order', 'wrong_account')",
            name=op.f("ck_payment_events_result"),
        ),
    )
    op.create_index(op.f("ix_payment_events_created_at"), "payment_events", ["created_at"])
    op.create_index(op.f("ix_payment_events_order_id"), "payment_events", ["order_id"])
    role = _app_role()
    grant = _sql_literal(f"GRANT SELECT, INSERT, UPDATE ON payment_events TO {role}")
    op.execute(
        f"""
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = {_sql_literal(role)}) AND current_user <> {_sql_literal(role)} THEN
    EXECUTE {grant};
  END IF;
END $$;
"""
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_payment_events_order_id"), table_name="payment_events")
    op.drop_index(op.f("ix_payment_events_created_at"), table_name="payment_events")
    op.drop_table("payment_events")
