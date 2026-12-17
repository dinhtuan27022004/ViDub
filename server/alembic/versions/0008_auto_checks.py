"""Lồng tiếng trước, sửa sau: kết quả máy tự kiểm (docs/adr/1010–1013).

- jobs.story (ADR 1011): khối đọc hiểu kịch bản và vai vế do khâu translate ghi (tóm tắt, bối cảnh, nhân vật,
  quan hệ); NULL khi chưa đọc hoặc kịch bản đã đổi mà chưa đọc lại.
- jobs.uncovered_speech (ADR 1013): các đoạn có tiếng người mà khâu asr chưa chép được câu nào, [{start, end}].
- segments.translation_reviewed, segments.translation_review (ADR 1012): LLM đã soát câu này chưa và đề nghị sửa
  gì (category, applied, previous_vi, suggested_vi, reject_reason, note).

Kết quả nghe lại giọng Việt (ADR 1014) nằm trong segments.tts_meta.verify nên không cần cột mới.

Revision ID: 0008_auto_checks
Revises: 0007_review_approved
Create Date: 2026-11-24
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0008_auto_checks"
down_revision: str | Sequence[str] | None = "0007_review_approved"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("jobs", sa.Column("story", postgresql.JSONB(), nullable=True))
    op.add_column(
        "jobs",
        sa.Column(
            "uncovered_speech", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False
        ),
    )
    op.add_column(
        "segments",
        sa.Column("translation_reviewed", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.add_column("segments", sa.Column("translation_review", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("segments", "translation_review")
    op.drop_column("segments", "translation_reviewed")
    op.drop_column("jobs", "uncovered_speech")
    op.drop_column("jobs", "story")
