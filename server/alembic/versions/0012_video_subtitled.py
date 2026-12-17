"""Video có phụ đề Việt trong hình để chọn lúc tải về: outputs.kind thêm 'video_subtitled' (docs/adr/1037).

Khâu mix ghi thêm output/r{n}/dubbed_subtitled.mp4 cạnh dubbed.mp4 và runner nhập thành dòng outputs kind
video_subtitled của cùng lượt. Hạ cấp xoá các dòng video_subtitled trước khi thu hẹp CHECK.

Revision ID: 0012_video_subtitled
Revises: 0011_payment_events
Create Date: 2026-12-11
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0012_video_subtitled"
down_revision: str | Sequence[str] | None = "0011_payment_events"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint(op.f("ck_outputs_kind"), "outputs", type_="check")
    op.create_check_constraint(
        op.f("ck_outputs_kind"), "outputs", "kind IN ('video', 'dubbed_audio', 'preview', 'video_subtitled')"
    )


def downgrade() -> None:
    op.execute("DELETE FROM outputs WHERE kind = 'video_subtitled'")
    op.drop_constraint(op.f("ck_outputs_kind"), "outputs", type_="check")
    op.create_check_constraint(
        op.f("ck_outputs_kind"), "outputs", "kind IN ('video', 'dubbed_audio', 'preview')"
    )
