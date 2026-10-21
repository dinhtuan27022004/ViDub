"""Lồng tiếng sẵn trước khi duyệt phụ đề (docs/adr/1007): jobs.run_params.review_approved.

Từ nay dịch xong thì khâu tts chạy ngay (lồng tiếng sẵn mọi câu) rồi job mới dừng chờ duyệt; tts xong mà lượt chạy
chưa có run_params.review_approved thì dừng ở awaiting_review. Trước thay đổi này tts chỉ chạy sau khi người dùng
bấm Tiếp tục, nên job nào có khâu tts đã chạy (khác pending) đều đã được duyệt: ghi cờ cho các job đó để job đang
lồng tiếng, lồng tiếng lỗi hay đã xong không bị dừng chờ duyệt lại.

Revision ID: 0007_review_approved
Revises: 0006_keep_original
Create Date: 2026-10-21
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0007_review_approved"
down_revision: str | Sequence[str] | None = "0006_keep_original"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        UPDATE jobs
        SET run_params = COALESCE(run_params, '{}'::jsonb) || '{"review_approved": true}'::jsonb
        WHERE EXISTS (
            SELECT 1 FROM job_stages s
            WHERE s.job_id = jobs.id AND s.stage = 'tts' AND s.status <> 'pending'
        )
        """
    )


def downgrade() -> None:
    op.execute("UPDATE jobs SET run_params = run_params - 'review_approved' WHERE run_params ? 'review_approved'")
