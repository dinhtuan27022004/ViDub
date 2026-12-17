"""GĐ2: sổ credit, khoản giữ, gói, đơn mua (kèm invoice_no), nhật ký quản trị và jobs.billing_kind.

credit_ledger và admin_audit_log chỉ thêm dòng: role ứng dụng chỉ có SELECT, INSERT (REVOKE UPDATE, DELETE)
cộng trigger forbid_update_delete() chặn UPDATE và DELETE với mọi role. Mọi job tạo trước khi bật sổ credit
có billing_kind exempt.

Revision ID: 0002_gd2
Revises: 0001_gd1
Create Date: 2026-10-11
"""

from __future__ import annotations

import re
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import context, op

revision: str = "0002_gd2"
down_revision: str | Sequence[str] | None = "0001_gd1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSONB = postgresql.JSONB(astext_type=sa.Text())
TS = sa.DateTime(timezone=True)

TABLES_GD2 = ("credit_packs", "orders", "credit_holds", "credit_ledger", "admin_audit_log")
APPEND_ONLY_GD2 = ("credit_ledger", "admin_audit_log")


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


def _created_at() -> sa.Column:
    return sa.Column("created_at", TS, server_default=sa.text("now()"), nullable=False)


def upgrade() -> None:
    # ---- jobs.billing_kind: cách tính credit của lượt hiện tại ----
    op.add_column("jobs", sa.Column("billing_kind", sa.Text(), nullable=True))
    op.create_check_constraint(
        op.f("ck_jobs_billing_kind"),
        "jobs",
        "billing_kind IN ('dub', 'new_version', 'rerender', 'exempt')",
    )
    # Job tạo trước khi bật sổ credit không bị tính phí.
    op.execute("UPDATE jobs SET billing_kind = 'exempt' WHERE billing_kind IS NULL")

    # ---- credit_packs ----
    op.create_table(
        "credit_packs",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("credits", sa.Integer(), nullable=False),
        sa.Column("price_vnd", sa.Integer(), nullable=False),
        sa.Column("badge", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        _created_at(),
        sa.Column("updated_at", TS, server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_credit_packs")),
        sa.UniqueConstraint("name", name=op.f("uq_credit_packs_name")),
        _ck("ck_credit_packs_credits_range", "credits BETWEEN 1 AND 10000"),
        _ck("ck_credit_packs_price_vnd_min", "price_vnd >= 1000"),
    )

    # ---- orders (mã GD-xxxxx và hoá đơn HĐ-xxxxx dùng chung một số từ order_code_seq) ----
    op.execute("CREATE SEQUENCE order_code_seq START WITH 10001")
    op.create_table(
        "orders",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column(
            "code",
            sa.Text(),
            server_default=sa.text("('GD-' || nextval('order_code_seq'::regclass))"),
            nullable=False,
        ),
        sa.Column("user_id", sa.Text(), nullable=False),
        sa.Column("pack_id", sa.Text(), nullable=False),
        sa.Column("pack_name", sa.Text(), nullable=False),
        sa.Column("credits", sa.Integer(), nullable=False),
        sa.Column("amount_vnd", sa.Integer(), nullable=False),
        sa.Column("method", sa.Text(), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("provider_ref", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("request_key", sa.Text(), nullable=True),
        sa.Column("invoice_no", sa.Text(), nullable=True),
        sa.Column("expires_at", TS, nullable=False),
        sa.Column("paid_at", TS, nullable=True),
        sa.Column("refunded_at", TS, nullable=True),
        _created_at(),
        sa.Column("failure_reason", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_orders")),
        sa.UniqueConstraint("code", name=op.f("uq_orders_code")),
        sa.UniqueConstraint("invoice_no", name=op.f("uq_orders_invoice_no")),
        sa.UniqueConstraint("user_id", "request_key", name=op.f("uq_orders_user_id_request_key")),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_orders_user_id_users")),
        sa.ForeignKeyConstraint(
            ["pack_id"], ["credit_packs.id"], name=op.f("fk_orders_pack_id_credit_packs")
        ),
        _ck("ck_orders_method", "method IN ('bank_qr', 'e_wallet', 'card')"),
        _ck("ck_orders_provider", "provider IN ('simulated', 'sandbox')"),
        _ck("ck_orders_status", "status IN ('pending', 'succeeded', 'failed', 'expired', 'refunded')"),
    )
    op.execute("ALTER SEQUENCE order_code_seq OWNED BY orders.code")
    op.create_index(
        op.f("uq_orders_user_id_pending"),
        "orders",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("status = 'pending'"),
    )
    op.create_index(op.f("ix_orders_user_id_created_at"), "orders", ["user_id", "created_at"])
    op.create_index(op.f("ix_orders_created_at"), "orders", ["created_at"])

    # ---- credit_holds ----
    op.create_table(
        "credit_holds",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("user_id", sa.Text(), nullable=False),
        sa.Column("job_id", sa.Text(), nullable=False),
        sa.Column("run_no", sa.Integer(), nullable=False),
        sa.Column("purpose", sa.Text(), nullable=False),
        sa.Column("voice_key", sa.Text(), nullable=False),
        sa.Column("job_title", sa.Text(), nullable=False),
        sa.Column("minutes", sa.Integer(), nullable=False),
        sa.Column("credits_per_minute", sa.Integer(), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("settled_reason", sa.Text(), nullable=True),
        _created_at(),
        sa.Column("settled_at", TS, nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_credit_holds")),
        sa.UniqueConstraint("job_id", "run_no", name=op.f("uq_credit_holds_job_id_run_no")),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_credit_holds_user_id_users")),
        _ck("ck_credit_holds_purpose", "purpose IN ('dub', 'new_version')"),
        _ck("ck_credit_holds_status", "status IN ('held', 'charged', 'released')"),
        _ck(
            "ck_credit_holds_settled_reason",
            "settled_reason IN ('completed', 'failed', 'cancelled', 'deleted')",
        ),
        _ck("ck_credit_holds_amount_positive", "amount > 0"),
    )
    op.create_index(
        op.f("uq_credit_holds_job_id_held"),
        "credit_holds",
        ["job_id"],
        unique=True,
        postgresql_where=sa.text("status = 'held'"),
    )
    op.create_index(op.f("ix_credit_holds_user_id_status"), "credit_holds", ["user_id", "status"])

    # ---- credit_ledger (chỉ thêm dòng) ----
    op.execute("CREATE SEQUENCE credit_ledger_seq_seq")
    op.create_table(
        "credit_ledger",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column(
            "seq",
            sa.BigInteger(),
            server_default=sa.text("nextval('credit_ledger_seq_seq'::regclass)"),
            nullable=False,
        ),
        sa.Column("user_id", sa.Text(), nullable=False),
        sa.Column("type", sa.Text(), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("balance_after", sa.Integer(), nullable=False),
        sa.Column("hold_id", sa.Text(), nullable=True),
        sa.Column("job_id", sa.Text(), nullable=True),
        sa.Column("order_id", sa.Text(), nullable=True),
        sa.Column("admin_id", sa.Text(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("memo", sa.Text(), nullable=True),
        sa.Column("idempotency_key", sa.Text(), nullable=False),
        _created_at(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_credit_ledger")),
        sa.UniqueConstraint("seq", name=op.f("uq_credit_ledger_seq")),
        sa.UniqueConstraint("idempotency_key", name=op.f("uq_credit_ledger_idempotency_key")),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_credit_ledger_user_id_users")),
        sa.ForeignKeyConstraint(
            ["hold_id"], ["credit_holds.id"], name=op.f("fk_credit_ledger_hold_id_credit_holds")
        ),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], name=op.f("fk_credit_ledger_order_id_orders")),
        sa.ForeignKeyConstraint(["admin_id"], ["users.id"], name=op.f("fk_credit_ledger_admin_id_users")),
        _ck(
            "ck_credit_ledger_type",
            "type IN ('signup_bonus', 'purchase', 'hold', 'charge', 'release', 'adjust', "
            "'purchase_reversal', 'expire')",
        ),
        _ck("ck_credit_ledger_balance_after_non_negative", "balance_after >= 0"),
    )
    op.execute("ALTER SEQUENCE credit_ledger_seq_seq OWNED BY credit_ledger.seq")
    op.create_index(op.f("ix_credit_ledger_user_id_seq"), "credit_ledger", ["user_id", sa.text("seq DESC")])

    # ---- admin_audit_log (chỉ thêm dòng) ----
    op.create_table(
        "admin_audit_log",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("actor_id", sa.Text(), nullable=False),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("target_user_id", sa.Text(), nullable=True),
        sa.Column("target", sa.Text(), nullable=True),
        sa.Column("before", JSONB, nullable=True),
        sa.Column("after", JSONB, nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("ledger_id", sa.Text(), nullable=True),
        sa.Column("ip", sa.Text(), nullable=True),
        _created_at(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_admin_audit_log")),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"], name=op.f("fk_admin_audit_log_actor_id_users")),
        sa.ForeignKeyConstraint(
            ["target_user_id"], ["users.id"], name=op.f("fk_admin_audit_log_target_user_id_users")
        ),
    )

    # ---- Chặn UPDATE và DELETE trên bảng chỉ thêm dòng (với mọi role, kể cả owner) ----
    op.execute(
        """
CREATE OR REPLACE FUNCTION forbid_update_delete() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION USING
    MESSAGE = 'Bảng ' || TG_TABLE_NAME || ' chỉ được thêm dòng, không được ' || TG_OP,
    ERRCODE = 'insufficient_privilege';
END;
$$
"""
    )
    for table in APPEND_ONLY_GD2:
        op.execute(
            f"CREATE TRIGGER trg_{table}_append_only BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION forbid_update_delete()"
        )

    # ---- Quyền: bảng mới tự có DML nhờ default privileges; thu hồi UPDATE, DELETE ở bảng chỉ thêm dòng ----
    role = _app_role()
    _if_app_role(
        [
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON credit_packs, orders, credit_holds TO {role}",
            f"GRANT SELECT, INSERT ON {', '.join(APPEND_ONLY_GD2)} TO {role}",
            f"REVOKE UPDATE, DELETE, TRUNCATE ON {', '.join(APPEND_ONLY_GD2)} FROM {role}",
            f"GRANT USAGE, SELECT ON SEQUENCE order_code_seq, credit_ledger_seq_seq TO {role}",
        ]
    )


def downgrade() -> None:
    for table in APPEND_ONLY_GD2:
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_append_only ON {table}")
    op.drop_table("admin_audit_log")
    op.drop_index(op.f("ix_credit_ledger_user_id_seq"), table_name="credit_ledger")
    op.drop_table("credit_ledger")
    op.execute("DROP SEQUENCE IF EXISTS credit_ledger_seq_seq")
    op.drop_index(op.f("ix_credit_holds_user_id_status"), table_name="credit_holds")
    op.drop_index(op.f("uq_credit_holds_job_id_held"), table_name="credit_holds")
    op.drop_table("credit_holds")
    op.drop_index(op.f("ix_orders_created_at"), table_name="orders")
    op.drop_index(op.f("ix_orders_user_id_created_at"), table_name="orders")
    op.drop_index(op.f("uq_orders_user_id_pending"), table_name="orders")
    op.drop_table("orders")
    op.execute("DROP SEQUENCE IF EXISTS order_code_seq")
    op.drop_table("credit_packs")
    op.execute("DROP FUNCTION IF EXISTS forbid_update_delete()")
    op.drop_constraint(op.f("ck_jobs_billing_kind"), "jobs", type_="check")
    op.drop_column("jobs", "billing_kind")
