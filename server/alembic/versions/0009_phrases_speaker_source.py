"""Câu nói theo cụm và gán người nói có LLM đọc kịch bản (docs/adr/1016, 1017).

- segments.vi_phrases (ADR 1016): câu Việt chia theo cụm lời gốc (chỗ diễn viên ngừng), nối bằng dấu cách đúng
  bằng vi; khâu translate và tác vụ retranslate, shorten ghi; NULL khi câu chỉ có một cụm hoặc người dùng đã sửa
  vi (khâu tts tự chia lại theo tỉ lệ thời lượng).
- segments.speaker_source, speaker_confidence, speaker_conflict, speaker_reason (ADR 1017): khâu diarize ghi ai
  quyết người nói của câu ('acoustic' model âm học, 'llm' LLM đọc kịch bản, 'user' người dùng đổi người nói),
  độ tin 0..1, cờ mâu thuẫn (âm học chắc nhưng LLM cho là người khác: giữ âm học, cần người dùng duyệt) và lý do
  ngắn của LLM. speaker_conflict NOT NULL mặc định false; các cột khác NULL khi chưa biết (job cũ, diarize
  không có bước LLM).

Khối attribution của job.json (tóm tắt bước gán người nói) không cần cột: lần xuất giữ nguyên khoá gốc lạ.

Revision ID: 0009_phrases_speaker_source
Revises: 0008_auto_checks
Create Date: 2026-11-25
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0009_phrases_speaker_source"
down_revision: str | Sequence[str] | None = "0008_auto_checks"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("segments", sa.Column("vi_phrases", postgresql.JSONB(), nullable=True))
    op.add_column("segments", sa.Column("speaker_source", sa.Text(), nullable=True))
    op.add_column("segments", sa.Column("speaker_confidence", sa.Double(), nullable=True))
    op.add_column(
        "segments",
        sa.Column("speaker_conflict", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.add_column("segments", sa.Column("speaker_reason", sa.Text(), nullable=True))
    op.create_check_constraint(
        op.f("ck_segments_speaker_source"), "segments", "speaker_source IN ('acoustic', 'llm', 'user')"
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_segments_speaker_source"), "segments", type_="check")
    op.drop_column("segments", "speaker_reason")
    op.drop_column("segments", "speaker_conflict")
    op.drop_column("segments", "speaker_confidence")
    op.drop_column("segments", "speaker_source")
    op.drop_column("segments", "vi_phrases")
