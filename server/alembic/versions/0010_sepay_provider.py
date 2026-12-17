"""Cổng thanh toán SePay (docs/adr/1029): orders.provider nhận thêm 'sepay'.

Revision ID: 0010_sepay_provider
Revises: 0009_phrases_speaker_source
Create Date: 2026-12-05
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0010_sepay_provider"
down_revision: str | Sequence[str] | None = "0009_phrases_speaker_source"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint(op.f("ck_orders_provider"), "orders", type_="check")
    op.create_check_constraint(
        op.f("ck_orders_provider"), "orders", "provider IN ('simulated', 'sandbox', 'sepay')"
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_orders_provider"), "orders", type_="check")
    op.create_check_constraint(op.f("ck_orders_provider"), "orders", "provider IN ('simulated', 'sandbox')")
