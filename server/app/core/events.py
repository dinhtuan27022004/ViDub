"""Sự kiện thời gian thực của job qua Redis Stream `events:{job_id}` (Hợp đồng API, mục SSE).

- Ghi bằng XADD MAXLEN ~1000; id sự kiện SSE chính là id của stream (ví dụ 1791369553000-0).
- Mỗi mục stream có hai trường: `event` (loại sự kiện) và `data` (JSON một dòng).
- Bảng job_events chỉ lưu vết job.status, stage.started, stage.completed, stage.failed (không lưu
  stage.progress, ping, segment.updated, speaker.updated, task.updated, address_matrix.updated,
  credit.updated); không dùng để gửi bù.
- Sự kiện do API phát sau khi thay đổi CSDL phải đi sau commit: truyền `after_commit=db` để hàm chỉ XADD
  khi transaction commit thành công (rollback thì bỏ). Dòng job_events ghi bằng transaction riêng sau XADD
  (cần stream_id).

Mỗi loại sự kiện có một hàm dựng đúng các trường của hợp đồng: job_status, stage_started, stage_progress,
stage_completed, stage_failed, segment_updated, speaker_updated, task_updated, address_matrix_updated,
credit_updated; ping_payload cho luồng SSE. Mọi hàm trả stream_id (hoặc None khi hẹn sau commit).
"""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any, cast

import redis
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.core.enums import PERSISTED_EVENT_TYPES, EventType
from app.core.redis import get_redis
from app.core.timeutil import iso_utc, now_iso, parse_iso_utc, utcnow
from app.db.models import JobEvent
from app.db.session import SessionLocal, run_after_commit
from app.ids import IdPrefix, ensure_id
from app.settings import get_settings

logger = logging.getLogger(__name__)

STREAM_PREFIX = "events:"


def stream_key(job_id: str) -> str:
    """Khoá Redis Stream của job: events:{job_id}."""
    return f"{STREAM_PREFIX}{ensure_id(job_id, IdPrefix.JOB)}"


def _json_default(value: Any) -> Any:
    if isinstance(value, datetime):
        return iso_utc(value)
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Decimal):
        return float(value)
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    if isinstance(value, set | frozenset | tuple):
        return list(value)
    raise TypeError(f"Không chuyển được sang JSON: {type(value).__name__}")


def dumps(data: Mapping[str, Any]) -> str:
    """JSON một dòng, giữ nguyên chữ tiếng Việt."""
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"), default=_json_default)


def _normalize(data: Mapping[str, Any]) -> dict[str, Any]:
    """Qua JSON một lần để dữ liệu ghi Redis và ghi job_events giống hệt nhau."""
    return json.loads(dumps(data))


# ---- Ghi sự kiện ----
def emit(
    job_id: str,
    event: EventType | str,
    data: Mapping[str, Any],
    *,
    after_commit: Session | None = None,
    persist_extra: Mapping[str, Any] | None = None,
    client: redis.Redis | None = None,
) -> str | None:
    """XADD một sự kiện vào events:{job_id}; loại cần lưu vết thì ghi thêm dòng job_events.

    after_commit: hẹn phát sau khi transaction của session này commit (trả None ngay).
    persist_extra: trường chỉ ghi vào job_events.data, không gửi qua SSE (ví dụ note khi approve).
    """
    event_type = EventType(event)
    if event_type == EventType.PING:
        raise ValueError("ping không ghi vào Redis Stream")
    payload = _normalize(data)
    extra = dict(persist_extra) if persist_extra else None
    stream_key(job_id)  # kiểm dạng job_id ngay, kể cả khi hẹn sau commit
    if after_commit is not None:

        def _publish_later() -> None:
            _publish(job_id, event_type, payload, extra, client)

        run_after_commit(after_commit, _publish_later)
        return None
    return _publish(job_id, event_type, payload, extra, client)


def _publish(
    job_id: str,
    event: EventType,
    payload: dict[str, Any],
    persist_extra: dict[str, Any] | None,
    client: redis.Redis | None,
) -> str:
    r = client or get_redis()
    maxlen = get_settings().EVENTS_STREAM_MAXLEN
    stream_id = str(
        r.xadd(
            stream_key(job_id),
            {"event": event.value, "data": dumps(payload)},
            maxlen=maxlen,
            approximate=True,
        )
    )
    if event in PERSISTED_EVENT_TYPES:
        _persist(job_id, stream_id, event, payload, persist_extra)
    return stream_id


def _persist(
    job_id: str,
    stream_id: str,
    event: EventType,
    payload: dict[str, Any],
    persist_extra: dict[str, Any] | None,
) -> None:
    data = {**payload, **(persist_extra or {})}
    stage = payload.get("stage") if event != EventType.JOB_STATUS else None
    at = payload.get("at")
    created_at = parse_iso_utc(at) if isinstance(at, str) else utcnow()
    try:
        with SessionLocal() as db:
            # Lưới an toàn: không bao giờ treo request vì chờ khoá khi chỉ ghi lưu vết.
            db.execute(text("SET LOCAL lock_timeout = '5s'"))
            db.add(
                JobEvent(
                    job_id=job_id,
                    stream_id=stream_id,
                    type=event.value,
                    stage=stage,
                    data=data,
                    created_at=created_at,
                )
            )
            db.commit()
    except IntegrityError:
        # Job đã bị xoá giữa chừng: bảng lưu vết không còn chỗ để ghi, bỏ qua.
        logger.warning("Không lưu được job_events cho %s (job không còn)", job_id)
    except OperationalError:
        logger.warning("Không lưu được job_events cho %s (chờ khoá quá lâu)", job_id, exc_info=True)


# ---- Hàm dựng từng loại sự kiện ----
def job_status(
    job_id: str,
    *,
    status: str,
    previous: str | None,
    progress: float,
    current_stage: str | None,
    queue_position: int | None,
    cancel_requested: bool,
    run_no: int,
    outputs_stale: bool,
    error: Mapping[str, Any] | None,
    note: str | None = None,
    at: str | None = None,
    after_commit: Session | None = None,
) -> str | None:
    """Trạng thái job đổi (hoặc cancel_requested bật). note (approve bằng script) chỉ lưu vào job_events."""
    data = {
        "job_id": job_id,
        "status": status,
        "previous": previous,
        "progress": progress,
        "current_stage": current_stage,
        "queue_position": queue_position,
        "cancel_requested": cancel_requested,
        "run_no": run_no,
        "outputs_stale": outputs_stale,
        "error": dict(error) if error is not None else None,
        "at": at or now_iso(),
    }
    extra = {"note": note} if note is not None else None
    return emit(job_id, EventType.JOB_STATUS, data, after_commit=after_commit, persist_extra=extra)


def job_status_snapshot(
    job_id: str,
    *,
    status: str,
    progress: float,
    current_stage: str | None,
    queue_position: int | None,
    cancel_requested: bool,
    run_no: int,
    outputs_stale: bool,
    error: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """Ảnh chụp job.status gửi đầu mỗi kết nối SSE (không id, previous null, không ghi Redis)."""
    return {
        "job_id": job_id,
        "status": status,
        "previous": None,
        "progress": progress,
        "current_stage": current_stage,
        "queue_position": queue_position,
        "cancel_requested": cancel_requested,
        "run_no": run_no,
        "outputs_stale": outputs_stale,
        "error": dict(error) if error is not None else None,
        "at": now_iso(),
    }


def stage_started(
    job_id: str,
    *,
    stage: str,
    run_no: int,
    adapter: str | None,
    message: str | None = None,
    at: str | None = None,
    after_commit: Session | None = None,
) -> str | None:
    """Runner bắt đầu một khâu; khâu GPU kèm message báo đang nạp model."""
    data = {
        "job_id": job_id,
        "stage": stage,
        "run_no": run_no,
        "adapter": adapter,
        "message": message,
        "at": at or now_iso(),
    }
    return emit(job_id, EventType.STAGE_STARTED, data, after_commit=after_commit)


def stage_progress(
    job_id: str,
    *,
    stage: str,
    progress: float,
    job_progress: float,
    message: str | None = None,
    at: str | None = None,
) -> str | None:
    """Tiến độ trong lúc khâu chạy (runner gộp còn tối đa 2 sự kiện mỗi giây). Không lưu job_events."""
    data = {
        "job_id": job_id,
        "stage": stage,
        "progress": progress,
        "job_progress": job_progress,
        "message": message,
        "at": at or now_iso(),
    }
    return emit(job_id, EventType.STAGE_PROGRESS, data)


def stage_completed(
    job_id: str,
    *,
    stage: str,
    status: str,
    elapsed_sec: float | None,
    job_progress: float,
    summary: Mapping[str, Any] | None = None,
    at: str | None = None,
    after_commit: Session | None = None,
) -> str | None:
    """Khâu kết thúc done. skipped còn trong hợp đồng sự kiện nhưng không khâu nào phát (docs/adr/1019)."""
    if status not in ("done", "skipped"):
        raise ValueError("stage.completed chỉ nhận status done hoặc skipped")
    data = {
        "job_id": job_id,
        "stage": stage,
        "status": status,
        "elapsed_sec": elapsed_sec,
        "job_progress": job_progress,
        "summary": dict(summary) if summary else {},
        "at": at or now_iso(),
    }
    return emit(job_id, EventType.STAGE_COMPLETED, data, after_commit=after_commit)


def stage_failed(
    job_id: str,
    *,
    stage: str,
    error: Mapping[str, Any],
    at: str | None = None,
    after_commit: Session | None = None,
) -> str | None:
    """Khâu vẫn lỗi sau khi hạ cấu hình 1 bậc; error là {code, message, details} với mã lỗi khâu."""
    data = {"job_id": job_id, "stage": stage, "error": dict(error), "at": at or now_iso()}
    return emit(job_id, EventType.STAGE_FAILED, data, after_commit=after_commit)


def segment_updated(
    job_id: str,
    *,
    segment_id: str,
    fields: Sequence[str],
    segment: Mapping[str, Any],
    task_id: str | None = None,
    at: str | None = None,
    after_commit: Session | None = None,
) -> str | None:
    """Một câu đổi ngoài luồng chạy hàng loạt; segment là bản đầy đủ như GET segment."""
    data = {
        "job_id": job_id,
        "segment_id": segment_id,
        "fields": list(fields),
        "task_id": task_id,
        "segment": dict(segment),
        "at": at or now_iso(),
    }
    return emit(job_id, EventType.SEGMENT_UPDATED, data, after_commit=after_commit)


def speaker_updated(
    job_id: str,
    *,
    speaker_id: str,
    fields: Sequence[str],
    affected_segments: int,
    speaker: Mapping[str, Any] | None,
    at: str | None = None,
    after_commit: Session | None = None,
) -> str | None:
    """Nhân vật đổi tên, giọng, mẫu, quan hệ hoặc bị gộp (speaker None khi bị xoá do gộp)."""
    data = {
        "job_id": job_id,
        "speaker_id": speaker_id,
        "fields": list(fields),
        "affected_segments": affected_segments,
        "speaker": dict(speaker) if speaker is not None else None,
        "at": at or now_iso(),
    }
    return emit(job_id, EventType.SPEAKER_UPDATED, data, after_commit=after_commit)


def task_updated(
    job_id: str,
    *,
    task_id: str,
    action: str,
    status: str,
    segment_id: str | None = None,
    queue_position: int | None = None,
    eta_hint: str | None = None,
    result: Mapping[str, Any] | None = None,
    error: Mapping[str, Any] | None = None,
    at: str | None = None,
    after_commit: Session | None = None,
) -> str | None:
    """Task lẻ gắn với job đổi trạng thái queued, running, done hoặc failed."""
    data = {
        "job_id": job_id,
        "task_id": task_id,
        "action": action,
        "status": status,
        "segment_id": segment_id,
        "queue_position": queue_position,
        "eta_hint": eta_hint,
        "result": dict(result) if result is not None else None,
        "error": dict(error) if error is not None else None,
        "at": at or now_iso(),
    }
    return emit(job_id, EventType.TASK_UPDATED, data, after_commit=after_commit)


def address_matrix_updated(
    job_id: str,
    *,
    reason: str,
    version: int,
    status: str,
    approved_version: int | None,
    changed_cells: Sequence[Mapping[str, Any]] = (),
    stale_segments: Sequence[str] = (),
    matrix: Mapping[str, Any] | None = None,
    at: str | None = None,
    after_commit: Session | None = None,
) -> str | None:
    """Ma trận xưng hô đổi: reason là suggested (address_suggest xong), edited (PUT) hoặc approved.

    matrix là bản đầy đủ như GET /address-matrix; stale_segments là danh sách seg_ id (rỗng khi chưa dịch).
    """
    data = {
        "job_id": job_id,
        "reason": reason,
        "version": version,
        "status": status,
        "approved_version": approved_version,
        "changed_cells": [dict(cell) for cell in changed_cells],
        "stale_segments": list(stale_segments),
        "matrix": dict(matrix) if matrix is not None else None,
        "at": at or now_iso(),
    }
    return emit(job_id, EventType.ADDRESS_MATRIX_UPDATED, data, after_commit=after_commit)


def credit_updated(
    job_id: str,
    *,
    run_no: int,
    kind: str,
    status: str,
    credits: int,
    hold_id: str | None,
    balance: int,
    held: int,
    at: str | None = None,
    after_commit: Session | None = None,
) -> str | None:
    """Khoản giữ credit của job đổi trạng thái; phát sau khi transaction commit. Không lưu job_events."""
    data = {
        "job_id": job_id,
        "run_no": run_no,
        "kind": kind,
        "status": status,
        "credits": credits,
        "hold_id": hold_id,
        "balance": balance,
        "held": held,
        "at": at or now_iso(),
    }
    return emit(job_id, EventType.CREDIT_UPDATED, data, after_commit=after_commit)


def ping_payload() -> dict[str, Any]:
    """Dữ liệu sự kiện ping (mỗi 15 giây, không id, không ghi Redis)."""
    return {"at": now_iso()}


# ---- Đọc lại cho SSE ----
def parse_entry(fields: Mapping[str, str]) -> tuple[str, dict[str, Any]]:
    """Mục stream -> (loại sự kiện, data)."""
    return fields["event"], json.loads(fields["data"])


def _stream_id_tuple(stream_id: str) -> tuple[int, int]:
    ms, _, seq = stream_id.partition("-")
    return int(ms), int(seq or 0)


def is_valid_stream_id(value: str) -> bool:
    try:
        _stream_id_tuple(value)
    except ValueError:
        return False
    return True


def replay_after(
    job_id: str,
    last_event_id: str,
    *,
    client: redis.Redis | None = None,
    count: int = 1000,
) -> tuple[list[tuple[str, str, dict[str, Any]]], bool]:
    """Sự kiện sau Last-Event-ID để gửi bù: ([(stream_id, event, data)], trimmed).

    trimmed=True khi id đã quá cũ (bị MAXLEN cắt) hoặc sai dạng: frontend phải tải lại job, segments,
    speakers.
    """
    r = client or get_redis()
    key = stream_key(job_id)
    if not is_valid_stream_id(last_event_id):
        return [], True
    first = cast("list[tuple[str, dict[str, str]]]", r.xrange(key, count=1))
    trimmed = False
    if first:
        first_id = first[0][0]
        # Có sự kiện bị cắt giữa last_event_id và mục cũ nhất còn lại.
        trimmed = _stream_id_tuple(last_event_id) < _stream_id_tuple(first_id) and _gap_exists(
            r, key, last_event_id, first_id
        )
    entries = cast("list[tuple[str, dict[str, str]]]", r.xrange(key, min=f"({last_event_id}", count=count))
    events = [(entry_id, *parse_entry(fields)) for entry_id, fields in entries]
    return events, trimmed


def _gap_exists(r: redis.Redis, key: str, last_event_id: str, first_id: str) -> bool:
    """last_event_id cũ hơn mục đầu tiên còn lại: có cắt nếu stream từng dài hơn số mục hiện có."""
    info = cast("dict[str, Any]", r.xinfo_stream(key))
    entries_added = int(info.get("entries-added", 0) or 0)
    length = int(info.get("length", 0) or 0)
    return entries_added > length


def sse_format(event: str, data: Mapping[str, Any], event_id: str | None = None) -> str:
    """Một khối SSE: [id], event, data JSON một dòng, dòng trống kết thúc."""
    lines = []
    if event_id is not None:
        lines.append(f"id: {event_id}")
    lines.append(f"event: {event}")
    lines.append(f"data: {dumps(data)}")
    return "\n".join(lines) + "\n\n"
