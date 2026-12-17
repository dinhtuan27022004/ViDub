"""GĐ1: bảng lõi của pipeline, tài khoản (users, login_attempts), ma trận xưng hô, owner_id.

Đợt GĐ1 theo Thiết kế hệ thống (Cơ sở dữ liệu): tạo users, login_attempts, job_address_matrix và owner_id
cho jobs, voices, tasks; cùng các bảng lõi jobs, job_stages, segments, speakers, voices, outputs, tasks,
job_events, job_metrics, mos_sets, mos_items, mos_sessions, mos_ratings. CSDL mới nên owner_id tạo NOT NULL
ngay; tài khoản hệ thống usr_00000001 được tạo ở đây (job cũ, nếu có, thuộc tài khoản này).
Role ứng dụng (dub_app) nhận SELECT, INSERT, UPDATE, DELETE trên mọi bảng và mặc định cho bảng tạo sau.

Revision ID: 0001_gd1
Revises:
Create Date: 2026-10-11
"""

from __future__ import annotations

import re
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import context, op

revision: str = "0001_gd1"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES_GD1 = (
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
)

JSONB = postgresql.JSONB(astext_type=sa.Text())
TS = sa.DateTime(timezone=True)


def _app_role() -> str:
    role = context.config.attributes.get("app_db_role", "dub_app")
    if not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", role):
        raise ValueError(f"Tên role ứng dụng không hợp lệ: {role!r}")
    return role


def _sql_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _if_app_role(statements: list[str]) -> None:
    """Chạy các lệnh cấp quyền khi role ứng dụng tồn tại và khác role đang chạy migration.

    Không dùng ký tự phần trăm trong khối DO để tránh xung đột với paramstyle của driver.
    """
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


def _created_at() -> sa.Column:
    return sa.Column("created_at", TS, server_default=sa.text("now()"), nullable=False)


def _updated_at() -> sa.Column:
    return sa.Column("updated_at", TS, server_default=sa.text("now()"), nullable=False)


def _ck(name: str, sqltext: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(sqltext, name=op.f(name))


def upgrade() -> None:
    # ---- users ----
    op.create_table(
        "users",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column("display_name", sa.Text(), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=True),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("balance", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("session_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("email_verified_at", TS, nullable=True),
        sa.Column("locked_at", TS, nullable=True),
        sa.Column("locked_reason", sa.Text(), nullable=True),
        sa.Column("locked_by", sa.Text(), nullable=True),
        sa.Column("totp_secret_enc", sa.Text(), nullable=True),
        sa.Column("last_active_at", TS, nullable=True),
        _created_at(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("email", name=op.f("uq_users_email")),
        sa.ForeignKeyConstraint(["locked_by"], ["users.id"], name=op.f("fk_users_locked_by_users")),
        _ck("ck_users_role", "role IN ('user', 'admin')"),
        _ck("ck_users_status", "status IN ('active', 'locked')"),
        _ck("ck_users_balance_non_negative", "balance >= 0"),
        _ck("ck_users_email_lowercase", "email = lower(email)"),
        _ck("ck_users_display_name_length", "char_length(display_name) BETWEEN 1 AND 60"),
    )

    # ---- voices ----
    op.create_table(
        "voices",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("owner_id", sa.Text(), nullable=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("gender", sa.Text(), nullable=True),
        sa.Column("audio_path", sa.Text(), nullable=False),
        sa.Column("duration", sa.Double(), nullable=False),
        sa.Column("ref_text", sa.Text(), nullable=True),
        sa.Column("source_type", sa.Text(), nullable=False),
        sa.Column("source_job_id", sa.Text(), nullable=True),
        sa.Column("source_speaker_label", sa.Text(), nullable=True),
        sa.Column("consent_note", sa.Text(), nullable=False),
        _created_at(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_voices")),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], name=op.f("fk_voices_owner_id_users")),
        _ck("ck_voices_gender", "gender IN ('male', 'female')"),
        _ck("ck_voices_source_type", "source_type IN ('upload', 'speaker')"),
    )
    op.create_index(op.f("ix_voices_owner_id"), "voices", ["owner_id"])

    # ---- jobs ----
    op.create_table(
        "jobs",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("current_stage", sa.Text(), nullable=True),
        sa.Column("source_lang", sa.Text(), nullable=False),
        sa.Column("detected_lang", sa.Text(), nullable=True),
        sa.Column("detected_lang_prob", sa.Double(), nullable=True),
        sa.Column("options", JSONB, nullable=False),
        sa.Column("input_filename", sa.Text(), nullable=False),
        sa.Column("input_ext", sa.Text(), nullable=False),
        sa.Column("sample_id", sa.Text(), nullable=True),
        sa.Column("duration", sa.Double(), nullable=True),
        sa.Column("has_video", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("media_info", JSONB, nullable=True),
        sa.Column("progress", sa.Double(), server_default=sa.text("0"), nullable=False),
        sa.Column("error", JSONB, nullable=True),
        sa.Column("cancel_requested", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("data_version", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("json_version", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("run_no", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("run_params", JSONB, nullable=True),
        sa.Column("outputs_stale", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("is_sample", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("archived", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        _created_at(),
        sa.Column("started_at", TS, nullable=True),
        sa.Column("finished_at", TS, nullable=True),
        _updated_at(),
        sa.Column("owner_id", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_jobs")),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], name=op.f("fk_jobs_owner_id_users")),
        _ck(
            "ck_jobs_status",
            "status IN ('queued', 'running', 'awaiting_speakers', 'awaiting_review', "
            "'completed', 'failed', 'cancelled')",
        ),
        _ck(
            "ck_jobs_current_stage",
            "current_stage IN ('extract', 'separate', 'asr', 'diarize', 'translate', 'tts', 'mix')",
        ),
        _ck("ck_jobs_source_lang", "source_lang IN ('auto', 'en', 'zh')"),
        _ck("ck_jobs_input_ext", "input_ext IN ('mp4', 'mkv', 'mov', 'webm')"),
        _ck("ck_jobs_run_no_positive", "run_no >= 1"),
    )
    op.create_index(op.f("ix_jobs_status_created_at"), "jobs", ["status", "created_at"])
    op.create_index(op.f("ix_jobs_owner_id_created_at"), "jobs", ["owner_id", "created_at"])

    # ---- job_stages ----
    op.create_table(
        "job_stages",
        sa.Column("job_id", sa.Text(), nullable=False),
        sa.Column("stage", sa.Text(), nullable=False),
        sa.Column("seq", sa.SmallInteger(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("queue", sa.Text(), nullable=False),
        sa.Column("adapter", sa.Text(), nullable=True),
        sa.Column("model", sa.Text(), nullable=True),
        sa.Column("profile", sa.Text(), nullable=True),
        sa.Column("config", JSONB, nullable=True),
        sa.Column("celery_task_id", sa.Text(), nullable=True),
        sa.Column("attempt", sa.SmallInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column("worker_id", sa.Text(), nullable=True),
        sa.Column("heartbeat_at", TS, nullable=True),
        sa.Column("progress", sa.Double(), server_default=sa.text("0"), nullable=False),
        sa.Column("message", sa.Text(), nullable=True),
        sa.Column("started_at", TS, nullable=True),
        sa.Column("finished_at", TS, nullable=True),
        sa.Column("elapsed_sec", sa.Double(), nullable=True),
        sa.Column("gpu_peak_mb", sa.Integer(), nullable=True),
        sa.Column("metrics", JSONB, nullable=True),
        sa.Column("error", JSONB, nullable=True),
        sa.PrimaryKeyConstraint("job_id", "stage", name=op.f("pk_job_stages")),
        sa.ForeignKeyConstraint(
            ["job_id"], ["jobs.id"], name=op.f("fk_job_stages_job_id_jobs"), ondelete="CASCADE"
        ),
        _ck(
            "ck_job_stages_stage",
            "stage IN ('extract', 'separate', 'asr', 'diarize', 'translate', 'tts', 'mix')",
        ),
        _ck("ck_job_stages_status", "status IN ('pending', 'running', 'done', 'failed', 'skipped')"),
        _ck("ck_job_stages_queue", "queue IN ('cpu', 'gpu')"),
        _ck("ck_job_stages_seq_range", "seq BETWEEN 1 AND 7"),
    )

    # ---- speakers ----
    op.create_table(
        "speakers",
        sa.Column("job_id", sa.Text(), nullable=False),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=True),
        sa.Column("relation", JSONB, nullable=True),
        sa.Column("gender", sa.Text(), nullable=True),
        sa.Column("voice_mode", sa.Text(), server_default=sa.text("'clone'"), nullable=False),
        sa.Column("voice_id", sa.Text(), nullable=True),
        sa.Column("ref_audio", sa.Text(), nullable=False),
        sa.Column("ref_spans", JSONB, nullable=False),
        sa.Column("ref_duration", sa.Double(), nullable=False),
        sa.Column("ref_text", sa.Text(), nullable=True),
        sa.Column("ref_lang", sa.Text(), nullable=True),
        sa.Column("ref_source", sa.Text(), nullable=False),
        sa.Column("segment_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("total_speech", sa.Double(), server_default=sa.text("0"), nullable=False),
        _updated_at(),
        sa.PrimaryKeyConstraint("job_id", "label", name=op.f("pk_speakers")),
        sa.ForeignKeyConstraint(
            ["job_id"], ["jobs.id"], name=op.f("fk_speakers_job_id_jobs"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["voice_id"], ["voices.id"], name=op.f("fk_speakers_voice_id_voices"), ondelete="RESTRICT"
        ),
        _ck("ck_speakers_voice_mode", "voice_mode IN ('clone', 'clone_per_line', 'voice')"),
        _ck("ck_speakers_ref_source", "ref_source IN ('auto', 'manual', 'upload')"),
        _ck("ck_speakers_gender", "gender IN ('male', 'female')"),
        _ck("ck_speakers_label_format", "label ~ '^SPK_[0-9]+$'"),
    )

    # ---- segments ----
    op.create_table(
        "segments",
        sa.Column("job_id", sa.Text(), nullable=False),
        sa.Column("idx", sa.Integer(), nullable=False),
        sa.Column("start_sec", sa.Double(), nullable=False),
        sa.Column("end_sec", sa.Double(), nullable=False),
        sa.Column("speaker_label", sa.Text(), nullable=True),
        sa.Column("addressee", sa.Text(), nullable=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("words", JSONB, server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("asr_confidence", sa.Double(), nullable=True),
        sa.Column("vi", sa.Text(), nullable=True),
        sa.Column("vi_max_chars", sa.Integer(), nullable=True),
        sa.Column("vi_edited", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("vi_stale", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("vi_matrix_version", sa.Integer(), nullable=True),
        sa.Column("address_mismatch", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("timing_edited", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("tts_status", sa.Text(), nullable=True),
        sa.Column("tts_stale", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("tts_audio", sa.Text(), nullable=True),
        sa.Column("tts_duration", sa.Double(), nullable=True),
        sa.Column("tts_target_duration", sa.Double(), nullable=True),
        sa.Column("tts_duration_mode", sa.SmallInteger(), nullable=True),
        sa.Column("tts_speed", sa.Double(), nullable=True),
        sa.Column("tts_seed", sa.Integer(), nullable=True),
        sa.Column("tts_hash", sa.Text(), nullable=True),
        sa.Column("tts_adapter", sa.Text(), nullable=True),
        sa.Column("tts_pre_speed", sa.Double(), nullable=True),
        sa.Column("tts_overflow_sec", sa.Double(), nullable=True),
        sa.Column("tts_meta", JSONB, nullable=True),
        _updated_at(),
        sa.PrimaryKeyConstraint("job_id", "idx", name=op.f("pk_segments")),
        sa.ForeignKeyConstraint(
            ["job_id"], ["jobs.id"], name=op.f("fk_segments_job_id_jobs"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["job_id", "speaker_label"],
            ["speakers.job_id", "speakers.label"],
            name=op.f("fk_segments_job_id_speaker_label_speakers"),
        ),
        _ck("ck_segments_start_before_end", "start_sec < end_sec"),
        _ck("ck_segments_idx_positive", "idx >= 1"),
        _ck("ck_segments_tts_status", "tts_status IN ('pending', 'running', 'done', 'failed')"),
        _ck("ck_segments_tts_duration_mode", "tts_duration_mode IN (1, 2, 3)"),
    )
    op.create_index(op.f("ix_segments_job_id_start_sec"), "segments", ["job_id", "start_sec"])

    # ---- job_address_matrix ----
    op.create_table(
        "job_address_matrix",
        sa.Column("job_id", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("self_terms", JSONB, nullable=False),
        sa.Column("suggested_self_terms", JSONB, server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("cells", JSONB, nullable=False),
        sa.Column("suggest_task_id", sa.Text(), nullable=True),
        sa.Column("approved_version", sa.Integer(), nullable=True),
        sa.Column("approved_at", TS, nullable=True),
        _updated_at(),
        sa.PrimaryKeyConstraint("job_id", name=op.f("pk_job_address_matrix")),
        sa.ForeignKeyConstraint(
            ["job_id"], ["jobs.id"], name=op.f("fk_job_address_matrix_job_id_jobs"), ondelete="CASCADE"
        ),
        _ck("ck_job_address_matrix_status", "status IN ('suggesting', 'ready')"),
    )

    # ---- outputs ----
    op.create_table(
        "outputs",
        sa.Column("job_id", sa.Text(), nullable=False),
        sa.Column("run_no", sa.Integer(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("tts_adapter", sa.Text(), nullable=False),
        sa.Column("mime", sa.Text(), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("duration", sa.Double(), nullable=True),
        _created_at(),
        sa.PrimaryKeyConstraint("job_id", "run_no", "kind", name=op.f("pk_outputs")),
        sa.ForeignKeyConstraint(
            ["job_id"], ["jobs.id"], name=op.f("fk_outputs_job_id_jobs"), ondelete="CASCADE"
        ),
        _ck("ck_outputs_kind", "kind IN ('video', 'dubbed_audio')"),
    )

    # ---- tasks ----
    op.create_table(
        "tasks",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("job_id", sa.Text(), nullable=True),
        sa.Column("owner_id", sa.Text(), nullable=False),
        sa.Column("segment_idx", sa.Integer(), nullable=True),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("params", JSONB, server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("result", JSONB, nullable=True),
        sa.Column("error", JSONB, nullable=True),
        _created_at(),
        sa.Column("finished_at", TS, nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tasks")),
        sa.ForeignKeyConstraint(
            ["job_id"], ["jobs.id"], name=op.f("fk_tasks_job_id_jobs"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], name=op.f("fk_tasks_owner_id_users")),
        _ck(
            "ck_tasks_action",
            "action IN ('retranslate', 'shorten', 'address_suggest', 'synthesize', 'preview')",
        ),
        _ck("ck_tasks_status", "status IN ('queued', 'running', 'done', 'failed')"),
    )
    op.create_index(op.f("ix_tasks_job_id_status"), "tasks", ["job_id", "status"])
    op.create_index(op.f("ix_tasks_owner_id"), "tasks", ["owner_id"])
    op.create_index(op.f("ix_tasks_status_created_at"), "tasks", ["status", "created_at"])

    # ---- job_events ----
    op.create_table(
        "job_events",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("job_id", sa.Text(), nullable=False),
        sa.Column("stream_id", sa.Text(), nullable=False),
        sa.Column("type", sa.Text(), nullable=False),
        sa.Column("stage", sa.Text(), nullable=True),
        sa.Column("data", JSONB, nullable=False),
        _created_at(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_job_events")),
        sa.ForeignKeyConstraint(
            ["job_id"], ["jobs.id"], name=op.f("fk_job_events_job_id_jobs"), ondelete="CASCADE"
        ),
        _ck(
            "ck_job_events_type",
            "type IN ('job.status', 'stage.completed', 'stage.failed', 'stage.started')",
        ),
        _ck(
            "ck_job_events_stage",
            "stage IN ('extract', 'separate', 'asr', 'diarize', 'translate', 'tts', 'mix')",
        ),
    )
    op.create_index(op.f("ix_job_events_job_id_id"), "job_events", ["job_id", "id"])

    # ---- job_metrics ----
    op.create_table(
        "job_metrics",
        sa.Column("job_id", sa.Text(), nullable=False),
        sa.Column("run_no", sa.Integer(), nullable=False),
        sa.Column("tts_adapter", sa.Text(), nullable=False),
        sa.Column("data", JSONB, nullable=False),
        sa.Column("computed_at", TS, server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("job_id", "run_no", name=op.f("pk_job_metrics")),
        sa.ForeignKeyConstraint(
            ["job_id"], ["jobs.id"], name=op.f("fk_job_metrics_job_id_jobs"), ondelete="CASCADE"
        ),
    )

    # ---- mos_sets ----
    op.create_table(
        "mos_sets",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'open'"), nullable=False),
        sa.Column("main", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("min_respondents", sa.Integer(), nullable=True),
        sa.Column("target_respondents", sa.Integer(), nullable=True),
        sa.Column("closed_at", TS, nullable=True),
        sa.Column("criteria", JSONB, nullable=False),
        _created_at(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_mos_sets")),
        _ck("ck_mos_sets_status", "status IN ('open', 'closed')"),
    )

    # ---- mos_items ----
    op.create_table(
        "mos_items",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("set_id", sa.Text(), nullable=False),
        sa.Column("system", sa.Text(), nullable=False),
        sa.Column("audio_path", sa.Text(), nullable=False),
        sa.Column("reference_path", sa.Text(), nullable=False),
        sa.Column("video_path", sa.Text(), nullable=True),
        sa.Column("text_vi", sa.Text(), nullable=False),
        sa.Column("src_job_id", sa.Text(), nullable=True),
        sa.Column("src_seg_idx", sa.Integer(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_mos_items")),
        sa.ForeignKeyConstraint(
            ["set_id"], ["mos_sets.id"], name=op.f("fk_mos_items_set_id_mos_sets"), ondelete="CASCADE"
        ),
    )
    op.create_index(op.f("ix_mos_items_set_id"), "mos_items", ["set_id"])

    # ---- mos_sessions ----
    op.create_table(
        "mos_sessions",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("set_id", sa.Text(), nullable=False),
        sa.Column("response_code", sa.Text(), nullable=False),
        sa.Column("rater_name", sa.Text(), nullable=True),
        sa.Column("item_order", JSONB, nullable=False),
        _created_at(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_mos_sessions")),
        sa.UniqueConstraint("response_code", name=op.f("uq_mos_sessions_response_code")),
        sa.ForeignKeyConstraint(["set_id"], ["mos_sets.id"], name=op.f("fk_mos_sessions_set_id_mos_sets")),
        _ck("ck_mos_sessions_rater_name_length", "rater_name IS NULL OR char_length(rater_name) <= 40"),
    )
    op.create_index(op.f("ix_mos_sessions_set_id"), "mos_sessions", ["set_id"])

    # ---- mos_ratings ----
    op.create_table(
        "mos_ratings",
        sa.Column("session_id", sa.Text(), nullable=False),
        sa.Column("item_id", sa.Text(), nullable=False),
        sa.Column("naturalness", sa.SmallInteger(), nullable=False),
        sa.Column("similarity", sa.SmallInteger(), nullable=True),
        sa.Column("sync", sa.SmallInteger(), nullable=True),
        sa.Column("comment", sa.Text(), nullable=True),
        _created_at(),
        sa.PrimaryKeyConstraint("session_id", "item_id", name=op.f("pk_mos_ratings")),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["mos_sessions.id"],
            name=op.f("fk_mos_ratings_session_id_mos_sessions"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["item_id"], ["mos_items.id"], name=op.f("fk_mos_ratings_item_id_mos_items"), ondelete="CASCADE"
        ),
        _ck("ck_mos_ratings_naturalness_range", "naturalness BETWEEN 1 AND 5"),
        _ck("ck_mos_ratings_similarity_range", "similarity BETWEEN 1 AND 5"),
        _ck("ck_mos_ratings_sync_range", "sync BETWEEN 1 AND 5"),
    )
    op.create_index(op.f("ix_mos_ratings_item_id"), "mos_ratings", ["item_id"])

    # ---- login_attempts ----
    op.create_table(
        "login_attempts",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("ip", sa.Text(), nullable=False),
        sa.Column("ok", sa.Boolean(), nullable=False),
        _created_at(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_login_attempts")),
        _ck("ck_login_attempts_scope", "scope IN ('user', 'admin')"),
    )
    op.create_index(
        op.f("ix_login_attempts_email_scope_created_at"),
        "login_attempts",
        ["email", "scope", sa.text("created_at DESC")],
    )

    # ---- Tài khoản hệ thống: X-API-Key, job import, script ----
    op.execute(
        """
INSERT INTO users (id, email, display_name, password_hash, role, status, balance, session_version)
VALUES ('usr_00000001', 'service@localhost', 'Tài khoản hệ thống', NULL, 'admin', 'active', 0, 1)
ON CONFLICT (id) DO NOTHING
"""
    )

    # ---- Quyền cho role ứng dụng ----
    role = _app_role()
    tables = ", ".join(TABLES_GD1)
    _if_app_role(
        [
            f"GRANT USAGE ON SCHEMA public TO {role}",
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON {tables} TO {role}",
            f"GRANT USAGE, SELECT ON SEQUENCE job_events_id_seq, login_attempts_id_seq TO {role}",
            # Bảng và sequence tạo sau (migration của các đợt sau) tự có quyền DML cho role ứng dụng.
            f"ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {role}",
            f"ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO {role}",
        ]
    )


def downgrade() -> None:
    role = _app_role()
    _if_app_role(
        [
            f"ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE SELECT, INSERT, UPDATE, DELETE ON TABLES FROM {role}",
            f"ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE USAGE, SELECT ON SEQUENCES FROM {role}",
        ]
    )
    op.drop_index(op.f("ix_login_attempts_email_scope_created_at"), table_name="login_attempts")
    op.drop_table("login_attempts")
    op.drop_index(op.f("ix_mos_ratings_item_id"), table_name="mos_ratings")
    op.drop_table("mos_ratings")
    op.drop_index(op.f("ix_mos_sessions_set_id"), table_name="mos_sessions")
    op.drop_table("mos_sessions")
    op.drop_index(op.f("ix_mos_items_set_id"), table_name="mos_items")
    op.drop_table("mos_items")
    op.drop_table("mos_sets")
    op.drop_table("job_metrics")
    op.drop_index(op.f("ix_job_events_job_id_id"), table_name="job_events")
    op.drop_table("job_events")
    op.drop_index(op.f("ix_tasks_status_created_at"), table_name="tasks")
    op.drop_index(op.f("ix_tasks_owner_id"), table_name="tasks")
    op.drop_index(op.f("ix_tasks_job_id_status"), table_name="tasks")
    op.drop_table("tasks")
    op.drop_table("outputs")
    op.drop_table("job_address_matrix")
    op.drop_index(op.f("ix_segments_job_id_start_sec"), table_name="segments")
    op.drop_table("segments")
    op.drop_table("speakers")
    op.drop_table("job_stages")
    op.drop_index(op.f("ix_jobs_owner_id_created_at"), table_name="jobs")
    op.drop_index(op.f("ix_jobs_status_created_at"), table_name="jobs")
    op.drop_table("jobs")
    op.drop_index(op.f("ix_voices_owner_id"), table_name="voices")
    op.drop_table("voices")
    op.drop_table("users")
