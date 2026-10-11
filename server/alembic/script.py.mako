"""${message}

Revision ID: ${up_revision}
Revises: ${down_revision | comma,n}
Create Date: ${create_date}

Ghi chú: migration mới tạo bảng thì role ứng dụng (dub_app) tự có SELECT, INSERT, UPDATE, DELETE nhờ
ALTER DEFAULT PRIVILEGES ở 0001; bảng chỉ thêm dòng phải REVOKE UPDATE, DELETE và gắn trigger
forbid_update_delete() như 0002. Giá trị enum ghi cứng trong migration, không import từ app.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
${imports if imports else ""}

revision: str = ${repr(up_revision)}
down_revision: str | Sequence[str] | None = ${repr(down_revision)}
branch_labels: str | Sequence[str] | None = ${repr(branch_labels)}
depends_on: str | Sequence[str] | None = ${repr(depends_on)}


def upgrade() -> None:
    ${upgrades if upgrades else "pass"}


def downgrade() -> None:
    ${downgrades if downgrades else "pass"}
