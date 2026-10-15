"""Câu không lời giữ tiếng gốc (docs/adr/0997): segments.keep_original, segments.keep_original_by.

Câu chỉ có tiếng hét, tiếng cười, cảm thán, tiếng thở (hoặc mô tả âm thanh trong ngoặc) không được dịch, không lồng
tiếng; khâu mix phát lại giọng gốc (stems/vocals.wav) ở khoảng đó. keep_original NOT NULL mặc định false;
keep_original_by ghi ai quyết định: 'rule' (luật của khâu dịch), 'llm' (LLM trả "<GIỮ>"), 'user' (người dùng bật
hoặc tắt trên trang Duyệt phụ đề; khâu dịch không đổi quyết định này), NULL khi chưa ai quyết định.

Revision ID: 0006_keep_original
Revises: 0005_syllables
Create Date: 2026-10-13
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0006_keep_original"
down_revision: str | Sequence[str] | None = "0005_syllables"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "segments", sa.Column("keep_original", sa.Boolean(), server_default=sa.false(), nullable=False)
    )
    op.add_column("segments", sa.Column("keep_original_by", sa.Text(), nullable=True))
    op.create_check_constraint(
        op.f("ck_segments_keep_original_by"), "segments", "keep_original_by IN ('rule', 'llm', 'user')"
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_segments_keep_original_by"), "segments", type_="check")
    op.drop_column("segments", "keep_original_by")
    op.drop_column("segments", "keep_original")
