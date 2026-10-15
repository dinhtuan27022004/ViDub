"""Ngân sách độ dài lời Việt theo âm tiết (docs/adr/0993): segments.vi_max_syllables, segments.vi_min_syllables.

vi_max_syllables = floor(độ dài khe / stages.tts.duration.sec_per_syllable của giọng TTS job dùng),
vi_min_syllables = max(1, ceil(options.translation.min_fill × vi_max_syllables)); khâu translate ghi vào job.json
và runner nhập vào hai cột này. Câu dịch trước bản này để NULL: API tính lại từ mốc thời gian khi đọc.
Cờ too_short (lời ít âm tiết hơn vi_min_syllables) tính khi đọc như too_long, không có cột.

Revision ID: 0005_syllables
Revises: 0004_preview
Create Date: 2026-10-13
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0005_syllables"
down_revision: str | Sequence[str] | None = "0004_preview"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("segments", sa.Column("vi_max_syllables", sa.Integer(), nullable=True))
    op.add_column("segments", sa.Column("vi_min_syllables", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("segments", "vi_min_syllables")
    op.drop_column("segments", "vi_max_syllables")
