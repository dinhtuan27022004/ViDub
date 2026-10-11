"""GĐ3: cài đặt giá (pricing_settings, chỉ thêm dòng) và auth_tokens (quên mật khẩu bằng email, F58).

Trước đợt này giá đọc từ configs/billing.yaml; từ đây dòng pricing_settings có id lớn nhất là hiện hành.
Migration thêm dòng đầu tiên với giá trị mặc định của kế hoạch: 1, 10, 5, 15, half, true, NULL, true, true.

Revision ID: 0003_gd3
Revises: 0002_gd2
Create Date: 2026-10-11
"""

from __future__ import annotations

import re
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import context, op

revision: str = "0003_gd3"
down_revision: str | Sequence[str] | None = "0002_gd2"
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


def _if_app_role(statements: list[str]) -> None:
    """Chạy các lệnh cấp quyền khi role ứng dụng tồn tại và khác role đang chạy migration."""
    role = _app_role()
    body = "\n".join(f"    EXECUTE {_sql_literal(stmt)};" for stmt in statements)
    skipped = _sql_literal(f"Bỏ qua cấp quyền: role {role} không tồn tại hoặc trùng role chạy migration")
    op.execute(
        f"""
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = {_sql_literal(role)}) AND current_user <> {_sql_literal(role)} THEN
{body}
  ELSE
    RAISE NOTICE USING MESSAGE = {skipped};
  END IF;
END $$;
"""
    )


def _ck(name: str, sqltext: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(sqltext, name=op.f(name))


def upgrade() -> None:
    # ---- pricing_settings (chỉ thêm dòng; id là version) ----
    op.create_table(
        "pricing_settings",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("credits_per_minute", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("signup_bonus", sa.Integer(), server_default=sa.text("10"), nullable=False),
        sa.Column("low_balance_threshold", sa.Integer(), server_default=sa.text("5"), nullable=False),
        sa.Column("order_expiry_minutes", sa.Integer(), server_default=sa.text("15"), nullable=False),
        sa.Column("new_voice_policy", sa.Text(), server_default=sa.text("'half'"), nullable=False),
        sa.Column("rerender_free", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("credit_expiry", sa.SmallInteger(), nullable=True),
        sa.Column("auto_refund_failed", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("auto_refund_cancelled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_by", sa.Text(), nullable=True),
        sa.Column("created_at", TS, server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_pricing_settings")),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_pricing_settings_created_by_users")
        ),
        _ck("ck_pricing_settings_credits_per_minute_range", "credits_per_minute BETWEEN 1 AND 20"),
        _ck("ck_pricing_settings_signup_bonus_range", "signup_bonus BETWEEN 0 AND 500"),
        _ck("ck_pricing_settings_low_balance_threshold_range", "low_balance_threshold BETWEEN 0 AND 100"),
        _ck("ck_pricing_settings_order_expiry_minutes_range", "order_expiry_minutes BETWEEN 5 AND 60"),
        _ck("ck_pricing_settings_new_voice_policy", "new_voice_policy IN ('full', 'half', 'free')"),
        _ck("ck_pricing_settings_credit_expiry", "credit_expiry IN (6, 12)"),
    )
    op.execute(
        "CREATE TRIGGER trg_pricing_settings_append_only BEFORE UPDATE OR DELETE ON pricing_settings "
        "FOR EACH ROW EXECUTE FUNCTION forbid_update_delete()"
    )
    # Dòng đầu tiên: giá trị mặc định của kế hoạch.
    op.execute(
        """
INSERT INTO pricing_settings (credits_per_minute, signup_bonus, low_balance_threshold, order_expiry_minutes,
                              new_voice_policy, rerender_free, credit_expiry, auto_refund_failed,
                              auto_refund_cancelled, created_by)
VALUES (1, 10, 5, 15, 'half', true, NULL, true, true, NULL)
"""
    )

    # ---- auth_tokens ----
    op.create_table(
        "auth_tokens",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Text(), nullable=False),
        sa.Column("purpose", sa.Text(), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column("expires_at", TS, nullable=False),
        sa.Column("used_at", TS, nullable=True),
        sa.Column("created_at", TS, server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_auth_tokens")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_auth_tokens_token_hash")),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_auth_tokens_user_id_users")),
        _ck("ck_auth_tokens_purpose", "purpose IN ('verify_email', 'reset_password')"),
    )
    op.create_index(op.f("ix_auth_tokens_user_id_purpose"), "auth_tokens", ["user_id", "purpose"])

    role = _app_role()
    _if_app_role(
        [
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON auth_tokens TO {role}",
            f"GRANT SELECT, INSERT ON pricing_settings TO {role}",
            f"REVOKE UPDATE, DELETE, TRUNCATE ON pricing_settings FROM {role}",
            f"GRANT USAGE, SELECT ON SEQUENCE pricing_settings_id_seq, auth_tokens_id_seq TO {role}",
        ]
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_auth_tokens_user_id_purpose"), table_name="auth_tokens")
    op.drop_table("auth_tokens")
    op.execute("DROP TRIGGER IF EXISTS trg_pricing_settings_append_only ON pricing_settings")
    op.drop_table("pricing_settings")
