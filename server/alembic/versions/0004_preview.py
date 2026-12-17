"""Bản xem trước 480p cho trình phát web: outputs.kind thêm 'preview' (output/r{n}/preview.mp4 do mix ghi).

Video lồng tiếng giữ nguyên luồng hình gốc (1080p) nên phát qua đường truyền chậm nặng; khâu mix ghi thêm bản
H.264 480p cạnh dubbed.mp4 và runner nhập thành dòng outputs kind preview của cùng lượt. Bản xem trước của video
gốc (input/source_preview.mp4, khâu extract) không có dòng outputs: đường dẫn suy từ ID như ảnh đại diện.
Hạ cấp xoá các dòng preview trước khi thu hẹp CHECK.

Revision ID: 0004_preview
Revises: 0003_gd3
Create Date: 2026-10-13
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0004_preview"
down_revision: str | Sequence[str] | None = "0003_gd3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint(op.f("ck_outputs_kind"), "outputs", type_="check")
    op.create_check_constraint(
        op.f("ck_outputs_kind"), "outputs", "kind IN ('video', 'dubbed_audio', 'preview')"
    )


def downgrade() -> None:
    op.execute("DELETE FROM outputs WHERE kind = 'preview'")
    op.drop_constraint(op.f("ck_outputs_kind"), "outputs", type_="check")
    op.create_check_constraint(op.f("ck_outputs_kind"), "outputs", "kind IN ('video', 'dubbed_audio')")
