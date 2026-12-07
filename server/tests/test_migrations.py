"""Migration GĐ1, GĐ2, GĐ3: lược đồ khớp models, CHECK khớp enum, quyền dub_app, trigger chỉ thêm dòng."""

from __future__ import annotations

import io
import re
import secrets
import warnings
from collections.abc import Iterator
from typing import Any

import pytest
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import CheckConstraint, Engine, create_engine, inspect, text
from sqlalchemy.exc import DBAPIError, IntegrityError, ProgrammingError
from sqlalchemy.pool import NullPool

from alembic import command
from app.db.base import Base
from app.db.models import ALL_TABLES, APPEND_ONLY_TABLES
from tests.conftest import (
    SERVER_DIR,
    TEST_APP_URL,
    TEST_OWNER_URL,
    MigratedDatabase,
    alembic_config,
)

GD1_TABLES = {
    "users",
    "voices",
    "jobs",
    "job_stages",
    "speakers",
    "segments",
    "job_address_matrix",
    "outputs",
    "tasks",
    "job_events",
    "job_metrics",
    "mos_sets",
    "mos_items",
    "mos_sessions",
    "mos_ratings",
    "login_attempts",
}
GD2_TABLES = {"credit_packs", "orders", "credit_holds", "credit_ledger", "admin_audit_log"}
GD3_TABLES = {"pricing_settings", "auth_tokens"}
PAYMENT_TABLES = {"payment_events"}  # 0011, docs/adr/1029


def _compare_default(
    context: Any,
    inspected_column: Any,
    metadata_column: Any,
    inspected_default: str | None,
    metadata_default: Any,
    rendered_metadata_default: str | None,
) -> bool | None:
    """Default dùng sequence chỉ khác cách viết (::regclass, next_value()): so tên sequence.

    Cột có sequence riêng (OWNED BY) được inspector của PostgreSQL coi như SERIAL nên default đọc về là None.
    """
    sequence = getattr(getattr(metadata_default, "arg", None), "sequence", None)
    if inspected_default is None and sequence is not None:
        # Default thật trong CSDL được kiểm riêng ở test_sequence_defaults.
        return False
    if inspected_default and "nextval(" in inspected_default:
        match = re.search(r"nextval\('([a-z_]+)'", inspected_default)
        assert match is not None
        sequence = getattr(getattr(metadata_default, "arg", None), "sequence", None)
        if sequence is not None:
            return bool(sequence.name != match.group(1))
        return match.group(1) not in str(rendered_metadata_default or "")
    return None


def test_all_24_tables(owner_engine: Engine) -> None:
    tables = set(inspect(owner_engine).get_table_names())
    assert len(ALL_TABLES) == 24
    assert tables == set(ALL_TABLES) | {"alembic_version"}
    assert set(ALL_TABLES) == GD1_TABLES | GD2_TABLES | GD3_TABLES | PAYMENT_TABLES


def test_models_match_migrated_schema(owner_engine: Engine) -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        with owner_engine.connect() as connection:
            context = MigrationContext.configure(
                connection,
                opts={"compare_type": True, "compare_server_default": _compare_default},
            )
            diff = compare_metadata(context, Base.metadata)
    assert diff == []


def _in_values(sql: str) -> set[str] | None:
    """Tập giá trị của biểu thức IN (...) / = ANY (ARRAY[...])."""
    if " IN (" not in sql and "ANY (ARRAY[" not in sql:
        return None
    quoted = re.findall(r"'([^']*)'", sql)
    if quoted:
        return set(quoted)
    numbers = re.findall(
        r"\b(\d+)\b", sql.split("IN", 1)[-1] if " IN (" in sql else sql.split("ARRAY", 1)[-1]
    )
    return set(numbers)


def test_sequence_defaults(owner_engine: Engine) -> None:
    with owner_engine.connect() as connection:
        defaults = dict(
            connection.execute(
                text(
                    "SELECT table_name || '.' || column_name, column_default FROM information_schema.columns "
                    "WHERE table_schema = 'public' AND column_default LIKE 'nextval(%' "
                    "OR (table_schema = 'public' AND column_default LIKE '%nextval(%')"
                )
            ).all()
        )
    assert defaults["credit_ledger.seq"] == "nextval('credit_ledger_seq_seq'::regclass)"
    assert defaults["orders.code"] == "('GD-'::text || nextval('order_code_seq'::regclass))"
    assert defaults["job_events.id"] == "nextval('job_events_id_seq'::regclass)"
    assert defaults["pricing_settings.id"] == "nextval('pricing_settings_id_seq'::regclass)"


def test_check_constraints_match_models(owner_engine: Engine) -> None:
    with owner_engine.connect() as connection:
        rows = connection.execute(
            text(
                "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint "
                "WHERE contype = 'c' AND connamespace = 'public'::regnamespace"
            )
        ).all()
    in_db = dict(rows)
    expected_names: set[str] = set()
    for table in Base.metadata.tables.values():
        for constraint in table.constraints:
            if not isinstance(constraint, CheckConstraint):
                continue
            name = str(constraint.name)
            expected_names.add(name)
            assert name in in_db, f"thiếu CHECK {name} trong CSDL"
            model_values = _in_values(str(constraint.sqltext))
            if model_values is not None:
                assert _in_values(in_db[name]) == model_values, name
    assert set(in_db) == expected_names


def test_spec_indexes(owner_engine: Engine) -> None:
    with owner_engine.connect() as connection:
        indexes = dict(
            connection.execute(
                text("SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = 'public'")
            ).all()
        )
    assert "(status, created_at)" in indexes["ix_jobs_status_created_at"]
    assert "(owner_id, created_at)" in indexes["ix_jobs_owner_id_created_at"]
    assert "(job_id, start_sec)" in indexes["ix_segments_job_id_start_sec"]
    assert "(email, scope, created_at DESC)" in indexes["ix_login_attempts_email_scope_created_at"]
    assert "(user_id, seq DESC)" in indexes["ix_credit_ledger_user_id_seq"]
    held = indexes["uq_credit_holds_job_id_held"]
    assert "UNIQUE" in held and "(job_id)" in held and "WHERE (status = 'held'::text)" in held
    pending = indexes["uq_orders_user_id_pending"]
    assert "UNIQUE" in pending and "(user_id)" in pending and "WHERE (status = 'pending'::text)" in pending
    assert "UNIQUE" in indexes["uq_credit_holds_job_id_run_no"]
    assert "UNIQUE" in indexes["uq_orders_user_id_request_key"]
    assert "UNIQUE" in indexes["uq_credit_ledger_idempotency_key"]
    assert "UNIQUE" in indexes["uq_mos_sessions_response_code"]


def test_seed_rows(db_reset: MigratedDatabase) -> None:
    with db_reset.owner_engine.connect() as connection:
        system = connection.execute(
            text("SELECT email, role, status, password_hash, balance FROM users WHERE id = 'usr_00000001'")
        ).one()
        assert tuple(system) == ("service@localhost", "admin", "active", None, 0)
        pricing = connection.execute(
            text(
                "SELECT id, credits_per_minute, signup_bonus, low_balance_threshold, order_expiry_minutes, "
                "new_voice_policy, rerender_free, credit_expiry, auto_refund_failed, auto_refund_cancelled "
                "FROM pricing_settings"
            )
        ).all()
    assert [tuple(row) for row in pricing] == [(1, 1, 10, 5, 15, "half", True, None, True, True)]


@pytest.fixture
def app_engine(db_reset: MigratedDatabase) -> Iterator[Engine]:
    engine = create_engine(TEST_APP_URL, poolclass=NullPool)
    yield engine
    engine.dispose()


def _insert_ledger(connection: Any, key: str) -> None:
    connection.execute(
        text(
            "INSERT INTO credit_ledger (id, user_id, type, amount, balance_after, idempotency_key) "
            "VALUES (:id, 'usr_00000001', 'adjust', 0, 0, :key)"
        ),
        {"id": "led_" + secrets.token_hex(4)[:8].replace("i", "1"), "key": key},
    )


def _insert_audit(connection: Any) -> None:
    connection.execute(
        text(
            "INSERT INTO admin_audit_log (id, actor_id, action) "
            "VALUES ('aud_00000aaa', 'usr_00000001', 'admin.login')"
        )
    )


@pytest.mark.parametrize("table", APPEND_ONLY_TABLES)
def test_app_role_cannot_update_or_delete_append_only(app_engine: Engine, table: str) -> None:
    with app_engine.begin() as connection:
        if table == "credit_ledger":
            _insert_ledger(connection, "adjust:test-1")
        elif table == "admin_audit_log":
            _insert_audit(connection)
        else:
            connection.execute(text("INSERT INTO pricing_settings (credits_per_minute) VALUES (2)"))
        count = connection.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()
        assert count >= 1
    for statement in (
        f"UPDATE {table} SET created_at = now()",
        f"DELETE FROM {table}",
        f"TRUNCATE {table}",
    ):
        with app_engine.connect() as connection, pytest.raises(ProgrammingError) as info:
            connection.execute(text(statement))
        assert "permission denied" in str(info.value)


@pytest.mark.parametrize("table", APPEND_ONLY_TABLES)
def test_trigger_blocks_owner_too(owner_engine: Engine, db_reset: MigratedDatabase, table: str) -> None:
    with owner_engine.begin() as connection:
        if table == "credit_ledger":
            _insert_ledger(connection, "adjust:test-owner")
        elif table == "admin_audit_log":
            _insert_audit(connection)
    for statement in (f"UPDATE {table} SET created_at = now()", f"DELETE FROM {table}"):
        with owner_engine.connect() as connection, pytest.raises(DBAPIError) as info:
            connection.execute(text(statement))
        assert "chỉ được thêm dòng" in str(info.value)


def test_app_role_has_dml_on_regular_tables(app_engine: Engine) -> None:
    with app_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO login_attempts (email, scope, ip, ok) "
                "VALUES ('a@example.com', 'user', '1.2.3.4', false)"
            )
        )
        connection.execute(text("UPDATE login_attempts SET ok = true"))
        connection.execute(text("DELETE FROM login_attempts"))
        connection.execute(text("UPDATE users SET last_active_at = now() WHERE id = 'usr_00000001'"))
    with app_engine.connect() as connection, pytest.raises(ProgrammingError):
        connection.execute(text("DELETE FROM alembic_version"))


def test_partial_unique_held_hold(app_engine: Engine) -> None:
    insert_hold = text(
        "INSERT INTO credit_holds (id, user_id, job_id, run_no, purpose, voice_key, job_title, minutes, "
        "credits_per_minute, amount, status) VALUES (:id, 'usr_00000001', 'job_7k2m9qxa', :run_no, 'dub', "
        "'indextts2_vi_m2', 'phim_mau_01', 6, 1, 6, :status)"
    )
    with app_engine.begin() as connection:
        connection.execute(insert_hold, {"id": "hld_00000001", "run_no": 1, "status": "held"})
        connection.execute(insert_hold, {"id": "hld_00000002", "run_no": 2, "status": "charged"})
    with app_engine.begin() as connection, pytest.raises(IntegrityError):
        connection.execute(insert_hold, {"id": "hld_00000003", "run_no": 3, "status": "held"})
    with app_engine.begin() as connection, pytest.raises(IntegrityError):
        connection.execute(insert_hold, {"id": "hld_00000004", "run_no": 1, "status": "released"})


def test_orders_code_sequence_and_one_pending(app_engine: Engine) -> None:
    with app_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO credit_packs (id, name, credits, price_vnd, is_active, sort_order) "
                "VALUES ('pack_3p5r7t9v', 'Gói Phổ biến', 100, 279000, true, 2)"
            )
        )
    insert_order = text(
        "INSERT INTO orders (id, user_id, pack_id, pack_name, credits, amount_vnd, method, provider, status, "
        "expires_at) VALUES (:id, 'usr_00000001', 'pack_3p5r7t9v', 'Gói Phổ biến', 100, 279000, 'bank_qr', "
        "'simulated', :status, now() + interval '15 minutes') RETURNING code"
    )
    with app_engine.begin() as connection:
        first = connection.execute(insert_order, {"id": "ord_00000001", "status": "pending"}).scalar_one()
        second = connection.execute(insert_order, {"id": "ord_00000002", "status": "expired"}).scalar_one()
    assert first == "GD-10001"
    assert second == "GD-10002"
    with app_engine.begin() as connection, pytest.raises(IntegrityError):
        connection.execute(insert_order, {"id": "ord_00000003", "status": "pending"})


def test_append_only_ledger_balance_check(app_engine: Engine) -> None:
    with app_engine.begin() as connection, pytest.raises(IntegrityError):
        connection.execute(
            text(
                "INSERT INTO credit_ledger (id, user_id, type, amount, balance_after, idempotency_key) "
                "VALUES ('led_00000001', 'usr_00000001', 'adjust', -1, -1, 'adjust:am')"
            )
        )


def test_offline_sql_generation() -> None:
    buffer = io.StringIO()
    config = Config(str(SERVER_DIR / "alembic.ini"), output_buffer=buffer)
    config.set_main_option("script_location", str(SERVER_DIR / "alembic"))
    config.set_main_option("sqlalchemy.url", TEST_OWNER_URL)
    config.attributes["configure_logger"] = False
    command.upgrade(config, "head", sql=True)
    sql = buffer.getvalue()
    assert "CREATE TABLE users" in sql
    assert "CREATE TRIGGER trg_credit_ledger_append_only" in sql
    assert "INSERT INTO pricing_settings" in sql


# ---- Nâng, hạ từng đợt trên một CSDL tạm (không đụng CSDL test dùng chung) ----
@pytest.fixture
def scratch_database(migrated_db: MigratedDatabase) -> Iterator[str]:
    name = f"dub_test_mig_{secrets.token_hex(4)}"
    admin_engine = create_engine(TEST_OWNER_URL, poolclass=NullPool, isolation_level="AUTOCOMMIT")
    try:
        with admin_engine.connect() as connection:
            if not connection.execute(
                text("SELECT rolcreatedb OR rolsuper FROM pg_roles WHERE rolname = current_user")
            ).scalar_one():
                pytest.skip("role chủ không có quyền CREATEDB")
            connection.execute(text(f'CREATE DATABASE "{name}"'))
            connection.execute(text(f'GRANT CONNECT ON DATABASE "{name}" TO dub_app'))
        url = TEST_OWNER_URL.rsplit("/", 1)[0] + f"/{name}"
        yield url
    finally:
        with admin_engine.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin_engine.dispose()


def _tables(engine: Engine) -> set[str]:
    return set(inspect(engine).get_table_names()) - {"alembic_version"}


def _default_acl_count(engine: Engine) -> int:
    with engine.connect() as connection:
        return int(connection.execute(text("SELECT count(*) FROM pg_default_acl")).scalar_one())


def test_upgrade_downgrade_round_trip(scratch_database: str) -> None:
    config = alembic_config(scratch_database)
    engine = create_engine(scratch_database, poolclass=NullPool)
    try:
        command.upgrade(config, "0001_gd1")
        assert _tables(engine) == GD1_TABLES
        with engine.connect() as connection:
            columns = {c["name"] for c in inspect(connection).get_columns("jobs")}
        assert "billing_kind" not in columns
        assert _default_acl_count(engine) == 2

        command.upgrade(config, "0002_gd2")
        assert _tables(engine) == GD1_TABLES | GD2_TABLES
        command.upgrade(config, "head")
        assert _tables(engine) == set(ALL_TABLES)

        # Job tạo trước đợt GĐ2 được đặt billing_kind exempt.
        command.downgrade(config, "0001_gd1")
        assert _tables(engine) == GD1_TABLES
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO jobs (id, title, status, source_lang, options, input_filename, input_ext, "
                    "owner_id) VALUES ('job_7k2m9qxa', 'phim_mau_01', 'completed', 'zh', '{}', "
                    "'phim_mau_01.mp4', 'mp4', 'usr_00000001')"
                )
            )
        command.upgrade(config, "head")
        with engine.connect() as connection:
            assert connection.execute(text("SELECT billing_kind FROM jobs")).scalar_one() == "exempt"

        command.downgrade(config, "base")
        assert _tables(engine) == set()
        assert _default_acl_count(engine) == 0
        with engine.connect() as connection:
            functions = connection.execute(
                text("SELECT count(*) FROM pg_proc WHERE proname = 'forbid_update_delete'")
            ).scalar_one()
            sequences = connection.execute(
                text(
                    "SELECT count(*) FROM pg_class "
                    "WHERE relkind = 'S' AND relnamespace = 'public'::regnamespace"
                )
            ).scalar_one()
        assert functions == 0
        assert sequences == 0

        command.upgrade(config, "head")
        assert _tables(engine) == set(ALL_TABLES)
        with engine.connect() as connection:
            context = MigrationContext.configure(
                connection, opts={"compare_type": True, "compare_server_default": _compare_default}
            )
            assert compare_metadata(context, Base.metadata) == []
    finally:
        engine.dispose()
