"""Đồng bộ CSDL <-> /data/jobs/{job_id}/job.json (Hợp đồng API: Ánh xạ sang job.json, Định dạng dữ liệu chung;
docs/adr/0102, 0201, 0822).

PostgreSQL là nguồn đúng cho API. Các khâu (tiến trình con dubcore) chỉ đọc và ghi job.json: runner xuất CSDL
ra file trước khâu (khi jobs.data_version > jobs.json_version) và nhập kết quả sau khâu.

Ánh xạ (CSDL/API -> job.json):
- Segment seg_00012 <-> "id": 12; start_sec/end_sec -> start/end; text, words, vi, vi_edited, vi_max_chars,
  vi_max_syllables, vi_min_syllables (ngân sách âm tiết, ADR 0993) giữ
  tên; speaker_label "SPK_0" -> speaker; addressee (SPK_n hoặc "all"); address_mismatch ->
  flags.address_mismatch (đọc được cả address_mismatch cấp segment); vi_stale và vi_matrix_version ->
  translation {stale, matrix_version}; tts_stale -> tts_stale; khối tts: tts_audio -> tts.audio
  ("tts/12.wav"), tts_duration, tts_target_duration, tts_duration_mode, tts_speed, tts_seed -> seed, tts_hash
  -> hash, tts_adapter -> adapter, tts_pre_speed -> pre_speed, tts_overflow_sec -> overflow_sec, phần còn lại
  của khối tts nằm trong tts_meta. version, timing_edited, tts_status là trường riêng của API, không xuất.
  keep_original, keep_original_by giữ tên (câu không lời giữ tiếng gốc, ADR 0997); câu keep_original xuất thêm
  translation.reason "nonverbal". vi_phrases giữ tên, chỉ xuất khi khác null (câu Việt chia theo cụm lời
  gốc, ADR 1016). speaker_source, speaker_confidence, speaker_reason giữ tên; speaker_conflict ->
  flags.speaker_conflict (gán người nói có LLM đọc kịch bản, ADR 1017). Khối attribution ở gốc không có cột:
  lần xuất giữ nguyên.
- Speaker: label là khoá trong speakers; name, relation, gender, voice_mode, voice_id; ref_audio
  ("refs/SPK_0.wav"), ref_spans, ref_duration, ref_text, ref_lang, ref_source.
- address_matrix {version, approved_version, self_terms, cells} theo nhãn SPK_n. Cột job_address_matrix lưu
  cells và self_terms theo đúng dạng job.json (from/to là SPK_n hoặc "all"); khi đọc, nhãn spk_n cũng được
  nhận và đổi về SPK_n.
- Gốc: "video": input/source.{ext}, "background": "stems/bgm.wav" (sau separate), options (gồm tts.adapter,
  translation.adapter của lượt hiện tại), run_no, run (jobs.run_params), status, source_lang, detected_lang,
  detected_lang_prob, duration, has_video; task_params khi xuất cho tác vụ lẻ.

Ghi file luôn qua dubcore.core.jobfile.save (file tạm rồi os.replace, giữ nguyên trường lạ) dưới khoá
jobfile.locked(job_dir). Nhập luôn kiểm schemas/job.schema.json và luật ngữ nghĩa
(dubcore.core.jobfile.validation_errors).
"""

from __future__ import annotations

import logging
import math
import re
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.core import storage
from app.core.address_gender import USER_GENDER_KEY, keep_user_gender
from app.core.enums import (
    STAGE_ORDER,
    KeepOriginalBy,
    MatrixStatus,
    OutputKind,
    SourceLang,
    SpeakerSource,
    StageName,
    StageStatus,
    TaskAction,
    TtsStatus,
    VoiceMode,
)
from app.core.job_views import default_speaker_name, label_of, label_sort_key
from app.core.media import MIME_MP4, MIME_WAV
from app.core.timeutil import iso_utc, parse_iso_utc, utcnow
from app.db.models import Job, JobAddressMatrix, JobMetrics, JobStage, Output, Segment, Speaker
from app.errors import ApiError
from app.ids import segment_id

logger = logging.getLogger(__name__)

# Câu không lời giữ tiếng gốc (ADR 0997): translation.reason trong job.json và giá trị của keep_original_by.
NONVERBAL_REASON = "nonverbal"
KEEP_ORIGINAL_BY = frozenset(item.value for item in KeepOriginalBy)
SPEAKER_SOURCES = frozenset(item.value for item in SpeakerSource)

__all__ = [
    "JOB_JSON_SCHEMA_VERSION",
    "ImportSummary",
    "JobImportError",
    "build_job_document",
    "export_job_json",
    "import_job_json",
    "import_task_results",
    "sync_previews",
]

JOB_JSON_SCHEMA_VERSION = "1.0"

# Khối tts của job.json: trường có cột riêng; phần còn lại vào tts_meta.
_TTS_COLUMNS: dict[str, str] = {
    "audio": "tts_audio",
    "duration": "tts_duration",
    "target_duration": "tts_target_duration",
    "duration_mode": "tts_duration_mode",
    "speed": "tts_speed",
    "seed": "tts_seed",
    "hash": "tts_hash",
    "adapter": "tts_adapter",
    "pre_speed": "tts_pre_speed",
    "overflow_sec": "tts_overflow_sec",
}
# Trường của khối tts cho phép null theo job.schema.json; trường khác null thì bỏ khỏi file.
_TTS_NULLABLE = frozenset({"seed", "target_duration"})
# Hai mốc thời gian (giây) coi như bằng nhau khi lệch không quá chừng này.
_TIME_EPS = 1e-6
DEFAULT_MAX_TOTAL_SPEEDUP = 1.3
DEFAULT_LOUDNESS_LUFS = -16.0


class JobImportError(ValueError):
    """job.json sau khâu sai schema hoặc thiếu file; errors là danh sách {field, issue}."""

    def __init__(self, message: str, errors: Iterable[Mapping[str, str]] = ()) -> None:
        self.errors = [dict(item) for item in errors]
        super().__init__(message)


@dataclass(frozen=True, slots=True)
class ImportSummary:
    """Kết quả nhập job.json sau một khâu hoặc tác vụ lẻ (dùng cho stage.completed.summary và sự kiện).

    segments, speakers: số câu và số nhân vật sau khi nhập; changed_segments: idx các câu có trường đổi (để
    phát segment.updated); address_mismatch: số câu lệch xưng hô (sau translate); matrix_changed: khâu
    translate vừa tự gợi ý hoặc tự duyệt ma trận xưng hô (để phát address_matrix.updated, docs/adr/1010).
    """

    segments: int
    speakers: int
    changed_segments: tuple[int, ...] = ()
    address_mismatch: int | None = None
    extra: Mapping[str, Any] = field(default_factory=dict)
    matrix_changed: bool = False


# =====================================================================================================
# Đọc CSDL
# =====================================================================================================
def _segments(db: Session, job_id: str) -> list[Segment]:
    return list(
        db.scalars(
            select(Segment).where(Segment.job_id == job_id).order_by(Segment.start_sec, Segment.idx)
        ).all()
    )


def _speakers(db: Session, job_id: str) -> list[Speaker]:
    rows = db.scalars(select(Speaker).where(Speaker.job_id == job_id)).all()
    return sorted(rows, key=lambda sp: label_sort_key(sp.label))


def _stage_status(db: Session, job_id: str, stage: StageName) -> str | None:
    return db.scalar(select(JobStage.status).where(JobStage.job_id == job_id, JobStage.stage == stage.value))


def _export_source_lang(job: Job) -> str:
    """source_lang của file: ngôn ngữ asr nhận ra khi options là auto (en hoặc zh), không thì như options."""
    if job.source_lang == SourceLang.AUTO and job.detected_lang in (SourceLang.EN, SourceLang.ZH):
        return str(job.detected_lang)
    return job.source_lang


def _matrix_doc(matrix: JobAddressMatrix, *, for_export: bool) -> dict[str, Any]:
    cells: list[dict[str, Any]] = []
    if not (for_export and matrix.status == MatrixStatus.SUGGESTING):
        for raw in matrix.cells or []:
            if not isinstance(raw, Mapping) or not raw.get("from") or not raw.get("to"):
                continue
            cells.append(
                {
                    "from": label_of(str(raw["from"])),
                    "to": label_of(str(raw["to"])),
                    "term": raw.get("term"),
                    "suggested_term": raw.get("suggested_term"),
                    "edited": bool(raw.get("edited", False)),
                    "line_count": int(raw.get("line_count") or 0),
                }
            )
    doc: dict[str, Any] = {
        "version": matrix.version,
        "approved_version": matrix.approved_version,
        "self_terms": {label_of(str(k)): str(v) for k, v in (matrix.self_terms or {}).items()},
        "cells": cells,
    }
    if not for_export:
        doc["status"] = matrix.status
        doc["suggested_self_terms"] = {
            label_of(str(k)): str(v) for k, v in (matrix.suggested_self_terms or {}).items()
        }
        doc["approved_at"] = iso_utc(matrix.approved_at)
        doc["suggest_task_id"] = matrix.suggest_task_id
    return doc


def _tts_doc(seg: Segment, *, for_export: bool) -> dict[str, Any] | None:
    if not seg.tts_audio:
        return None
    if for_export:
        return {
            "audio": seg.tts_audio,
            "duration": seg.tts_duration,
            "target_duration": seg.tts_target_duration,
            "duration_mode": seg.tts_duration_mode,
            "speed": seg.tts_speed,
            "hash": seg.tts_hash,
        }
    block: dict[str, Any] = {}
    meta = seg.tts_meta or {}
    for key, value in meta.items():
        if key not in _TTS_COLUMNS:
            block[key] = value
    for key, column in _TTS_COLUMNS.items():
        value = getattr(seg, column)
        if value is None and key not in _TTS_NULLABLE:
            continue
        block[key] = value
    return block


def _segment_doc(seg: Segment, *, for_export: bool) -> dict[str, Any]:
    doc: dict[str, Any] = {
        "id": seg.idx,
        "start": seg.start_sec,
        "end": seg.end_sec,
        "speaker": seg.speaker_label,
        "addressee": seg.addressee,
        "text": seg.text,
        "words": list(seg.words or []),
        "vi": seg.vi,
        "vi_edited": bool(seg.vi_edited),
        "vi_max_chars": seg.vi_max_chars,
        "vi_max_syllables": seg.vi_max_syllables,
        "vi_min_syllables": seg.vi_min_syllables,
    }
    if for_export:
        doc["address_mismatch"] = bool(seg.address_mismatch)
        doc["translation"] = {"stale": bool(seg.vi_stale)}
    else:
        doc["asr_confidence"] = seg.asr_confidence
        if seg.vi_phrases is not None:
            doc["vi_phrases"] = [str(part) for part in seg.vi_phrases]
        doc["speaker_source"] = seg.speaker_source
        doc["speaker_confidence"] = seg.speaker_confidence
        doc["speaker_reason"] = seg.speaker_reason
        doc["translation"] = {"stale": bool(seg.vi_stale), "matrix_version": seg.vi_matrix_version}
        if seg.translation_reviewed:
            doc["translation"]["reviewed"] = True
        if seg.translation_review:
            doc["translation"]["review"] = dict(seg.translation_review)
        doc["flags"] = {
            "address_mismatch": bool(seg.address_mismatch),
            "speaker_conflict": bool(seg.speaker_conflict),
        }
    doc["keep_original"] = bool(seg.keep_original)
    doc["keep_original_by"] = seg.keep_original_by
    if seg.keep_original:
        doc["translation"]["reason"] = NONVERBAL_REASON
    doc["tts_stale"] = bool(seg.tts_stale)
    doc["tts"] = _tts_doc(seg, for_export=for_export)
    return doc


def _speaker_doc(sp: Speaker, *, for_export: bool) -> dict[str, Any]:
    doc: dict[str, Any] = {
        "name": sp.name,
        "relation": dict(sp.relation) if sp.relation else None,
        "ref_audio": sp.ref_audio,
        "voice_mode": sp.voice_mode,
        "voice_id": sp.voice_id,
    }
    if not for_export:
        doc.update(
            {
                "gender": sp.gender,
                "ref_spans": list(sp.ref_spans or []),
                "ref_duration": sp.ref_duration,
                "ref_text": sp.ref_text,
                "ref_lang": sp.ref_lang,
                "ref_source": sp.ref_source,
                "segment_count": sp.segment_count,
                "total_speech": sp.total_speech,
            }
        )
    return doc


def build_job_document(db: Session, job: Job, *, for_export: bool) -> dict[str, Any]:
    """Dựng job.json từ CSDL theo bảng ánh xạ ở đầu module.

    for_export=True (GET /jobs/{job_id}/export, outputs/job_json): thêm schema_version JOB_JSON_SCHEMA_VERSION
    và job_id; segment có address_mismatch cấp segment, translation {stale}, tts_stale, khối tts gồm audio,
    duration, target_duration, duration_mode, speed, hash; address_matrix có cells đủ trường {from, to, term,
    suggested_term, edited, line_count}; không xuất version, timing_edited, flags, tts.status, đường dẫn tuyệt
    đối hay trường nội bộ (run, task_params, tts_meta). Khâu chưa chạy thì trường tương ứng là null (vi null,
    tts null, background null trước separate). for_export=False (runner): đủ trường các khâu cần (flags,
    translation.matrix_version, khối tts đầy đủ kể cả tts_meta, run, status), đúng schemas/job.schema.json.
    """
    separated = _stage_status(db, job.id, StageName.SEPARATE) == StageStatus.DONE
    matrix = db.get(JobAddressMatrix, job.id)
    doc: dict[str, Any] = {}
    if for_export:
        doc["schema_version"] = JOB_JSON_SCHEMA_VERSION
    doc["job_id"] = job.id
    doc["video"] = storage.input_source_rel(job.input_ext)
    doc["source_lang"] = _export_source_lang(job)
    if for_export:
        doc["background"] = "stems/bgm.wav" if separated else None
    else:
        doc["status"] = job.status
        doc["detected_lang"] = job.detected_lang
        doc["detected_lang_prob"] = job.detected_lang_prob
        if job.duration is not None:
            doc["duration"] = job.duration
        doc["has_video"] = bool(job.has_video)
        audio = (job.media_info or {}).get("audio")
        if isinstance(audio, Mapping):
            doc["audio"] = dict(audio)
        if separated:
            doc["vocals"] = "stems/vocals.wav"
            doc["background"] = "stems/bgm.wav"
        run = dict(job.run_params or {})
        doc["run_no"] = job.run_no
        doc["run"] = {
            "run_no": job.run_no,
            "from_stage": run.get("from_stage"),
            "only_stale": bool(run.get("only_stale", False)),
            "keep_manual_edits": bool(run.get("keep_manual_edits", True)),
        }
    doc["options"] = dict(job.options)
    doc["speakers"] = {sp.label: _speaker_doc(sp, for_export=for_export) for sp in _speakers(db, job.id)}
    doc["address_matrix"] = _matrix_doc(matrix, for_export=for_export) if matrix is not None else None
    if job.story:
        doc["story"] = dict(job.story)
    if job.uncovered_speech:
        doc["uncovered_speech"] = [dict(span) for span in job.uncovered_speech]
    doc["segments"] = [_segment_doc(seg, for_export=for_export) for seg in _segments(db, job.id)]
    return doc


# =====================================================================================================
# Xuất cho runner
# =====================================================================================================
def export_job_json(
    db: Session,
    job_id: str,
    stage: StageName | TaskAction | None,
    *,
    force: bool = False,
    task_params: Mapping[str, Mapping[str, Any]] | None = None,
) -> Path:
    """Runner gọi trước khâu (stage) hoặc tác vụ lẻ (TaskAction): khi data_version > json_version (hoặc force,
    hoặc có task_params) thì ghi build_job_document(for_export=False) ra /data/jobs/{job_id}/job.json và đặt
    json_version = data_version. stage translate: xuất ma trận đã duyệt (approved_version); rerun từ translate
    với keep_manual_edits=false đã xoá vi trước đó. task_params: khoá seg_00012 -> tham số từng câu
    (synthesize {task_id, seed, duration_mode, target_duration[, duration_factor]}, retranslate {task_id,
    hint}, shorten {task_id, max_chars}). stage None: chỉ đồng bộ (tạo job). Không commit (người gọi
    commit việc đổi json_version). Trả đường dẫn job.json.
    """
    from dubcore.core import jobfile

    job = db.get(Job, job_id)
    if job is None:
        raise ApiError("JOB_NOT_FOUND")
    job_root = storage.job_dir(job_id)
    path = storage.job_json_path(job_id)
    stale = (job.data_version or 0) > (job.json_version or 0)
    if not (force or task_params or stale or not path.is_file()):
        return path
    doc = build_job_document(db, job, for_export=False)
    if task_params:
        doc["task_params"] = {str(key): dict(value) for key, value in task_params.items()}
    errors = jobfile.validation_errors(doc)
    if errors:
        raise JobImportError(f"job.json xuất từ CSDL không hợp lệ ({stage})", errors)
    job_root.mkdir(parents=True, exist_ok=True)
    with jobfile.locked(job_root):
        existing: dict[str, Any] = {}
        if path.is_file():
            try:
                existing = jobfile.load(job_root)
            except jobfile.JobFileError:
                logger.warning("job.json của %s hỏng, ghi lại từ CSDL", job_id)
                existing = {}
        merged = {key: value for key, value in existing.items() if key not in doc and key != "task_params"}
        merged.update(doc)
        jobfile.save(job_root, merged)
    job.json_version = job.data_version
    return path


# =====================================================================================================
# Nhập kết quả khâu
# =====================================================================================================
def _load_validated(job_id: str) -> dict[str, Any]:
    from dubcore.core import jobfile

    try:
        doc = jobfile.load(storage.job_dir(job_id))
    except jobfile.JobFileError as exc:
        raise JobImportError(str(exc), [{"field": "$", "issue": str(exc)}]) from exc
    errors = jobfile.validation_errors(doc)
    if errors:
        raise JobImportError("job.json không hợp lệ theo job.schema.json", errors)
    return doc


# Cờ còn đọc được ở cấp segment khi không có trong flags (dạng export, và speaker_conflict trước khi khâu
# diarize chuyển vào flags).
_SEGMENT_LEVEL_FLAGS = frozenset({"address_mismatch", "speaker_conflict"})


def _flag(seg: Mapping[str, Any], name: str) -> bool:
    flags = seg.get("flags")
    if isinstance(flags, Mapping) and name in flags:
        return bool(flags[name])
    return bool(seg.get(name, False)) if name in _SEGMENT_LEVEL_FLAGS else False


def _speaker_stats(segments: Iterable[Mapping[str, Any]]) -> dict[str, tuple[int, float]]:
    stats: dict[str, tuple[int, float]] = {}
    for seg in segments:
        label = seg.get("speaker")
        if not isinstance(label, str):
            continue
        count, total = stats.get(label, (0, 0.0))
        stats[label] = (count + 1, total + max(0.0, float(seg["end"]) - float(seg["start"])))
    return stats


def _speaker_row(job_id: str, label: str, data: Mapping[str, Any], stats: tuple[int, float]) -> Speaker:
    name = data.get("name")
    if not isinstance(name, str) or not name.strip() or name.strip() == label:
        name = default_speaker_name(label)
    voice_mode = str(data.get("voice_mode") or VoiceMode.CLONE.value)
    voice_id = data.get("voice_id") if voice_mode == VoiceMode.VOICE else None
    ref_audio = data.get("ref_audio") or storage.ref_audio_rel(label)
    relation = data.get("relation") if isinstance(data.get("relation"), Mapping) else None
    return Speaker(
        job_id=job_id,
        label=label,
        name=name.strip(),
        relation=dict(relation) if relation else None,
        gender=data.get("gender") if data.get("gender") in ("male", "female") else None,
        voice_mode=voice_mode,
        voice_id=voice_id if isinstance(voice_id, str) else None,
        ref_audio=str(ref_audio),
        ref_spans=[dict(span) for span in data.get("ref_spans") or [] if isinstance(span, Mapping)],
        ref_duration=float(data.get("ref_duration") or 0.0),
        ref_text=data.get("ref_text") if isinstance(data.get("ref_text"), str) else None,
        ref_lang=data.get("ref_lang") if isinstance(data.get("ref_lang"), str) else None,
        ref_source=str(data.get("ref_source") or "auto"),
        segment_count=int(data.get("segment_count") or stats[0]),
        total_speech=round(float(data.get("total_speech") or stats[1]), 3),
    )


def _apply_tts_block(seg: Segment, block: Mapping[str, Any]) -> None:
    for key, column in _TTS_COLUMNS.items():
        value = block.get(key)
        if key == "duration_mode" and value not in (1, 2, 3):
            value = None
        setattr(seg, column, value)
    meta = {key: value for key, value in block.items() if key not in _TTS_COLUMNS}
    seg.tts_meta = meta or None
    seg.tts_status = TtsStatus.DONE.value


def _bump(seg: Segment) -> None:
    seg.version = (seg.version or 1) + 1


def _import_extract(job: Job, doc: Mapping[str, Any]) -> None:
    if isinstance(doc.get("duration"), int | float):
        job.duration = float(doc["duration"])
    if isinstance(doc.get("has_video"), bool):
        job.has_video = doc["has_video"]
    audio = doc.get("audio")
    media = dict(job.media_info or {})
    if isinstance(audio, Mapping):
        media["audio"] = dict(audio)
    job.media_info = media


def _import_separate(job: Job) -> None:
    missing = [
        rel
        for rel, path in (
            ("stems/vocals.wav", storage.stems_vocals_path(job.id)),
            ("stems/bgm.wav", storage.stems_bgm_path(job.id)),
        )
        if not path.is_file()
    ]
    if missing:
        raise JobImportError(
            "Khâu separate không tạo đủ stem", [{"field": rel, "issue": "không có file"} for rel in missing]
        )


def _import_asr(db: Session, job: Job, doc: Mapping[str, Any]) -> list[int]:
    old_versions = dict(
        db.execute(select(Segment.idx, Segment.version).where(Segment.job_id == job.id)).all()
    )
    db.execute(delete(Segment).where(Segment.job_id == job.id))
    db.execute(delete(JobAddressMatrix).where(JobAddressMatrix.job_id == job.id))
    db.execute(delete(Speaker).where(Speaker.job_id == job.id))
    db.flush()
    changed: list[int] = []
    for raw in doc.get("segments") or []:
        idx = int(raw["id"])
        db.add(
            Segment(
                job_id=job.id,
                idx=idx,
                start_sec=float(raw["start"]),
                end_sec=float(raw["end"]),
                text=str(raw.get("text") or ""),
                words=[dict(word) for word in raw.get("words") or [] if isinstance(word, Mapping)],
                asr_confidence=raw.get("asr_confidence"),
                version=int(old_versions.get(idx, 0)) + 1,
            )
        )
        changed.append(idx)
    if job.source_lang == SourceLang.AUTO:
        job.detected_lang = doc.get("detected_lang") if isinstance(doc.get("detected_lang"), str) else None
        prob = doc.get("detected_lang_prob")
        job.detected_lang_prob = float(prob) if isinstance(prob, int | float) else None
    job.uncovered_speech = _uncovered_speech(doc)
    job.story = None  # câu đổi hết: kịch bản cần đọc lại
    db.flush()
    return changed


def _uncovered_speech(doc: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Đoạn có tiếng người mà khâu asr chưa chép được câu nào (docs/adr/1013), [{start, end}] làm tròn 2 chữ
    số."""
    spans: list[dict[str, Any]] = []
    for raw in doc.get("uncovered_speech") or []:
        if not isinstance(raw, Mapping):
            continue
        try:
            start, end = float(raw["start"]), float(raw["end"])
        except (KeyError, TypeError, ValueError):
            continue
        if end > start:
            spans.append({"start": round(start, 2), "end": round(end, 2)})
    return spans


STORY_NAME_KEY = "name"


def _import_story(db: Session, job: Job, doc: Mapping[str, Any]) -> bool:
    """Khối story của khâu translate hoặc task address_suggest (docs/adr/1011): ghi jobs.story (null khi kịch
    bản đổi mà chưa đọc lại). Nhân vật còn tên mặc định (“Nhân vật n”) nhận tên máy đọc được từ lời thoại; tên
    người dùng đã đặt không bị đổi. Trả True khi có nhân vật được đặt tên."""
    if "story" not in doc:
        return False
    story = doc.get("story")
    job.story = dict(story) if isinstance(story, Mapping) else None
    characters = (story or {}).get("characters") if isinstance(story, Mapping) else None
    if not isinstance(characters, Mapping):
        return False
    speakers = _speakers(db, job.id)
    user_genders = {
        sp.label: (sp.relation or {}).get("gender")
        for sp in speakers
        if (sp.relation or {}).get(USER_GENDER_KEY) and isinstance(characters.get(sp.label), Mapping)
    }
    if user_genders and job.story is not None:  # giới tính người dùng đặt thắng giới tính máy đọc (ADR 1036)
        job.story = {
            **job.story,
            "characters": {
                **characters,
                **{lab: {**characters[lab], "gender": g} for lab, g in user_genders.items()},
            },
        }
    renamed = False
    for sp in speakers:
        info = characters.get(sp.label)
        suggested = info.get(STORY_NAME_KEY) if isinstance(info, Mapping) else None
        if not isinstance(suggested, str) or not suggested.strip():
            continue
        if sp.name and sp.name not in (default_speaker_name(sp.label), sp.label):
            continue
        sp.name = suggested.strip()[:60]
        renamed = True
    return renamed


def _apply_review(seg: Segment, raw: Mapping[str, Any]) -> None:
    """translation.reviewed, translation.review của câu (docs/adr/1012)."""
    translation = raw.get("translation") if isinstance(raw.get("translation"), Mapping) else {}
    seg.translation_reviewed = bool(translation.get("reviewed", False))
    review = translation.get("review")
    seg.translation_review = dict(review) if isinstance(review, Mapping) else None


def _syllable_budget(raw: Mapping[str, Any]) -> tuple[int | None, int | None]:
    """(vi_max_syllables, vi_min_syllables) của câu trong job.json; thiếu hay sai thì None (API tính khi
    đọc)."""

    def positive(value: Any) -> int | None:
        return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None

    high, low = positive(raw.get("vi_max_syllables")), positive(raw.get("vi_min_syllables"))
    if high is None:
        return None, None
    return high, low if low is not None and low <= high else None


def _apply_keep_original(seg: Segment, raw: Mapping[str, Any]) -> None:
    """keep_original, keep_original_by của câu trong job.json (khâu dịch, retranslate); file không có thì giữ
    giá trị cũ."""
    if isinstance(raw.get("keep_original"), bool):
        seg.keep_original = raw["keep_original"]
    if "keep_original_by" in raw:
        by = raw.get("keep_original_by")
        seg.keep_original_by = by if by in KEEP_ORIGINAL_BY else None
    if seg.keep_original:
        seg.address_mismatch = False


def _vi_phrases(raw: Mapping[str, Any]) -> list[str] | None:
    """vi_phrases của câu trong job.json (ADR 1016): danh sách chuỗi; thiếu, null hay sai dạng thì None
    (khâu tts tự chia lại theo tỉ lệ thời lượng)."""
    parts = raw.get("vi_phrases")
    if not isinstance(parts, list) or not parts or not all(isinstance(part, str) for part in parts):
        return None
    return list(parts)


def _apply_speaker_attribution(seg: Segment, raw: Mapping[str, Any]) -> None:
    """speaker_source, speaker_confidence, speaker_reason, flags.speaker_conflict khâu diarize ghi (ADR 1017);
    file không có thì NULL và false (diarize không có bước LLM)."""
    source = raw.get("speaker_source")
    seg.speaker_source = source if source in SPEAKER_SOURCES else None
    confidence = raw.get("speaker_confidence")
    seg.speaker_confidence = (
        float(confidence)
        if isinstance(confidence, int | float) and not isinstance(confidence, bool) and 0 <= confidence <= 1
        else None
    )
    reason = raw.get("speaker_reason")
    seg.speaker_reason = reason.strip() if isinstance(reason, str) and reason.strip() else None
    seg.speaker_conflict = _flag(raw, "speaker_conflict")


def _apply_diarize_keep(seg: Segment, raw: Mapping[str, Any]) -> None:
    """Đơn vị không lời (tiếng cười, tiếng hét) khâu diarize tách thành câu keep_original (ADR 1017): ghi
    theo file khi file nói giữ tiếng gốc; quyết định của người dùng (keep_original_by user) không bị đổi, file
    không nói gì thì giữ giá trị cũ."""
    if raw.get("keep_original") is not True or seg.keep_original_by == KeepOriginalBy.USER:
        return
    by = raw.get("keep_original_by")
    seg.keep_original = True
    seg.keep_original_by = by if by in KEEP_ORIGINAL_BY else None
    seg.address_mismatch = False


def _apply_syllable_budget(seg: Segment, raw: Mapping[str, Any]) -> None:
    """Ghi ngân sách âm tiết khâu dịch hoặc tác vụ lẻ trả về; file không có thì giữ giá trị cũ."""
    high, low = _syllable_budget(raw)
    if high is not None:
        seg.vi_max_syllables, seg.vi_min_syllables = high, low


def _doc_geometry(raw: Mapping[str, Any]) -> tuple[float, float, str, list[dict[str, Any]]]:
    words = [dict(word) for word in raw.get("words") or [] if isinstance(word, Mapping)]
    return (float(raw["start"]), float(raw["end"]), str(raw.get("text") or ""), words)


def _bare_text(text: str) -> str:
    """Lời bỏ dấu câu, khoảng trắng và hoa thường (như dubcore.audio.attribution.punctuated_text)."""
    return re.sub(r"[\W_]+", "", text, flags=re.UNICODE).lower()


def _was_split(seg: Segment, raw: Mapping[str, Any]) -> bool:
    """Câu trong file khác câu trong CSDL về mốc hoặc lời gốc (diarize đã tách hoặc gộp câu này). Lời chỉ khác
    dấu câu (LLM của khâu diarize thêm dấu câu, ADR 1017) không tính là đổi: bản dịch vẫn đúng."""
    start, end, text, _words = _doc_geometry(raw)
    return (
        abs(float(seg.start_sec) - start) > _TIME_EPS
        or abs(float(seg.end_sec) - end) > _TIME_EPS
        or _bare_text(seg.text) != _bare_text(text)
    )


def _reset_after_split(seg: Segment, raw: Mapping[str, Any]) -> None:
    """Câu bị diarize tách (mốc, lời gốc đổi): bản dịch và giọng cũ không còn đúng, lấy lại phần asr."""
    seg.start_sec, seg.end_sec, seg.text, seg.words = _doc_geometry(raw)
    confidence = raw.get("asr_confidence")
    seg.asr_confidence = float(confidence) if isinstance(confidence, int | float) else None
    seg.vi = raw.get("vi") if isinstance(raw.get("vi"), str) else None
    seg.vi_max_chars = raw.get("vi_max_chars") if isinstance(raw.get("vi_max_chars"), int) else None
    seg.vi_max_syllables, seg.vi_min_syllables = _syllable_budget(raw)
    seg.vi_phrases = None
    seg.vi_edited = False
    seg.vi_stale = False
    seg.vi_matrix_version = None
    seg.address_mismatch = False
    seg.translation_reviewed = False
    seg.translation_review = None
    seg.keep_original = False
    seg.keep_original_by = None
    seg.timing_edited = False
    for column in _TTS_COLUMNS.values():
        setattr(seg, column, None)
    seg.tts_meta = None
    seg.tts_status = None
    seg.tts_stale = False


def _import_diarize(db: Session, job: Job, doc: Mapping[str, Any]) -> list[int]:
    """Nhân vật và nhãn người nói của câu theo file. diarize có thể tách câu chứa lời hai người (phần đầu giữ
    id cũ với mốc và lời gốc mới, phần sau là câu mới id lớn nhất + 1) hoặc gộp câu (docs/adr/1017) nên câu
    trong CSDL được dựng theo đúng danh sách của file (thêm câu mới, câu đổi mốc hoặc lời bỏ bản dịch và
    giọng cũ, câu không còn thì xoá). Mọi câu nhận speaker_source, speaker_confidence, speaker_reason,
    flags.speaker_conflict của file; câu không lời file đánh keep_original (keep_original_by llm hoặc rule)
    được giữ tiếng gốc, trừ câu người dùng đã quyết."""
    raw_segments = [seg for seg in doc.get("segments") or [] if isinstance(seg, Mapping)]
    speakers_doc = doc.get("speakers") or {}
    stats = _speaker_stats(raw_segments)
    rows = {seg.idx: seg for seg in _segments(db, job.id)}
    labels = sorted({*speakers_doc.keys(), *stats.keys()}, key=label_sort_key)
    db.execute(update(Segment).where(Segment.job_id == job.id).values(speaker_label=None))
    db.execute(delete(JobAddressMatrix).where(JobAddressMatrix.job_id == job.id))
    job.story = None  # nhân vật đổi: kịch bản cần đọc lại (docs/adr/1011)
    db.execute(delete(Speaker).where(Speaker.job_id == job.id))
    db.flush()
    for label in labels:
        data = speakers_doc.get(label) if isinstance(speakers_doc.get(label), Mapping) else {}
        db.add(_speaker_row(job.id, label, data or {}, stats.get(label, (0, 0.0))))
    db.flush()
    in_file = {int(raw["id"]) for raw in raw_segments}
    gone = sorted(idx for idx in rows if idx not in in_file)
    if gone:
        db.execute(delete(Segment).where(Segment.job_id == job.id, Segment.idx.in_(gone)))
        db.flush()
    changed: list[int] = []
    for raw in raw_segments:
        idx = int(raw["id"])
        label = raw.get("speaker") if isinstance(raw.get("speaker"), str) else None
        seg = rows.get(idx)
        if seg is None:
            start, end, text, words = _doc_geometry(raw)
            confidence = raw.get("asr_confidence")
            fresh = Segment(
                job_id=job.id,
                idx=idx,
                start_sec=start,
                end_sec=end,
                speaker_label=label,
                addressee=raw.get("addressee") if isinstance(raw.get("addressee"), str) else None,
                text=text,
                words=words,
                asr_confidence=float(confidence) if isinstance(confidence, int | float) else None,
                keep_original=False,
                version=1,
            )
            _apply_speaker_attribution(fresh, raw)
            _apply_diarize_keep(fresh, raw)
            db.add(fresh)
            changed.append(idx)
            continue
        if _was_split(seg, raw):
            _reset_after_split(seg, raw)
        else:
            # Lời chỉ khác dấu câu: nhận lời có dấu câu của file, giữ bản dịch và giọng.
            seg.text = str(raw.get("text") or "")
        _apply_speaker_attribution(seg, raw)
        _apply_diarize_keep(seg, raw)
        seg.speaker_label = label
        if "addressee" in raw:
            seg.addressee = raw.get("addressee") if isinstance(raw.get("addressee"), str) else None
        _bump(seg)
        changed.append(idx)
    db.flush()
    return changed


def _import_translate_matrix(db: Session, job: Job, doc: Mapping[str, Any]) -> bool:
    """Khâu translate tự lo ma trận xưng hô (docs/adr/1010): file có ma trận đã duyệt mà CSDL chưa có, còn
    suggesting hoặc khác version thì nhập như kết quả address_suggest (addressee, relation, ô, tự xưng) rồi
    duyệt; cùng version mà CSDL chưa duyệt thì chỉ ghi approved_version, approved_at. Trả True khi ma trận
    trong CSDL đổi."""
    file_matrix = doc.get("address_matrix") if isinstance(doc.get("address_matrix"), Mapping) else None
    if file_matrix is None:
        return False
    version, approved = file_matrix.get("version"), file_matrix.get("approved_version")
    if not isinstance(version, int) or approved != version:
        return False
    matrix = db.get(JobAddressMatrix, job.id)
    if matrix is not None and matrix.status == MatrixStatus.READY and matrix.version == version:
        if matrix.approved_version == version:
            return False
    else:
        _import_address_suggest(db, job, doc)
        matrix = db.get(JobAddressMatrix, job.id)
        assert matrix is not None
    matrix.version = version
    matrix.approved_version = version
    approved_at = file_matrix.get("approved_at")
    matrix.approved_at = parse_iso_utc(approved_at) if isinstance(approved_at, str) else utcnow()
    matrix.suggest_task_id = None
    db.flush()
    return True


def _import_translate(db: Session, job: Job, doc: Mapping[str, Any]) -> tuple[list[int], int]:
    rows = {seg.idx: seg for seg in _segments(db, job.id)}
    changed: list[int] = []
    mismatch = 0
    for raw in doc.get("segments") or []:
        seg = rows.get(int(raw["id"]))
        if seg is None:
            continue
        translation = raw.get("translation") if isinstance(raw.get("translation"), Mapping) else {}
        vi = raw.get("vi") if isinstance(raw.get("vi"), str) else None
        mismatch_flag = _flag(raw, "address_mismatch")
        before = (seg.vi, seg.vi_max_chars, seg.address_mismatch, seg.vi_stale, seg.vi_edited)
        before_syllables = (seg.vi_max_syllables, seg.vi_min_syllables)
        before_keep = (seg.keep_original, seg.keep_original_by)
        before_review = (seg.translation_reviewed, seg.translation_review)
        before_phrases = seg.vi_phrases
        vi_changed = vi != seg.vi
        _apply_keep_original(seg, raw)
        _apply_review(seg, raw)
        seg.vi = vi
        seg.vi_phrases = _vi_phrases(raw)
        if isinstance(raw.get("vi_max_chars"), int):
            seg.vi_max_chars = raw["vi_max_chars"]
        _apply_syllable_budget(seg, raw)
        seg.vi_edited = bool(raw.get("vi_edited", seg.vi_edited))
        seg.address_mismatch = mismatch_flag
        seg.vi_stale = bool(translation.get("stale", False))
        matrix_version = translation.get("matrix_version")
        seg.vi_matrix_version = matrix_version if isinstance(matrix_version, int) else seg.vi_matrix_version
        if seg.tts_audio and (vi_changed or raw.get("tts_stale") is True):
            seg.tts_stale = True
        if seg.keep_original:  # giữ tiếng gốc: không sinh giọng Việt cho câu này
            seg.tts_stale = False
            seg.address_mismatch = False
        if seg.address_mismatch:
            mismatch += 1
        if (
            before != (seg.vi, seg.vi_max_chars, seg.address_mismatch, seg.vi_stale, seg.vi_edited)
            or before_syllables != (seg.vi_max_syllables, seg.vi_min_syllables)
            or before_keep != (seg.keep_original, seg.keep_original_by)
            or before_review != (seg.translation_reviewed, seg.translation_review)
            or before_phrases != seg.vi_phrases
        ):
            _bump(seg)
            changed.append(seg.idx)
    db.flush()
    return changed, mismatch


def _import_tts(db: Session, job: Job, doc: Mapping[str, Any]) -> list[int]:
    rows = {seg.idx: seg for seg in _segments(db, job.id)}
    changed: list[int] = []
    for raw in doc.get("segments") or []:
        seg = rows.get(int(raw["id"]))
        block = raw.get("tts")
        if seg is None or not isinstance(block, Mapping):
            continue
        before = (seg.tts_hash, seg.tts_audio, seg.tts_duration, seg.tts_stale, seg.tts_status)
        _apply_tts_block(seg, block)
        seg.tts_stale = bool(raw.get("tts_stale", False))
        if before != (seg.tts_hash, seg.tts_audio, seg.tts_duration, seg.tts_stale, seg.tts_status):
            _bump(seg)
            changed.append(seg.idx)
    db.flush()
    return changed


def _percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    rank = max(0, math.ceil(fraction * len(ordered)) - 1)
    return ordered[min(rank, len(ordered) - 1)]


def _mix_metrics(db: Session, job: Job, doc: Mapping[str, Any], outputs: Mapping[str, Any]) -> dict[str, Any]:
    """Phần thời gian, sai lệch thời lượng, tốc độ và độ to của job_metrics (ghi ngay khi mix xong)."""
    options = job.options or {}
    max_atempo = float(((options.get("mix") or {}).get("max_atempo")) or 1.3)
    errors: list[float] = []
    within = 0
    measured = 0
    speeds: list[float] = []
    overflows: list[float] = []
    end_errors: list[float] = []
    segments_with_tts = 0
    translated = 0
    mismatch = 0
    applied = outputs.get("applied_speed") if isinstance(outputs.get("applied_speed"), Mapping) else {}
    for raw in doc.get("segments") or []:
        if isinstance(raw.get("vi"), str) and raw["vi"].strip():
            translated += 1
            if _flag(raw, "address_mismatch"):
                mismatch += 1
        block = raw.get("tts")
        if not isinstance(block, Mapping):
            continue
        segments_with_tts += 1
        # Độ dài sau atempo của mix khi có (docs/adr/1008), không thì độ dài file tts.
        placed = block.get("placed_duration")
        duration = placed if isinstance(placed, int | float) else block.get("duration")
        target = block.get("target_duration") or (float(raw["end"]) - float(raw["start"]))
        end_error = block.get("end_error_sec")
        if isinstance(end_error, int | float):
            end_errors.append(float(end_error))
        if isinstance(duration, int | float) and isinstance(target, int | float) and target > 0:
            err = abs(float(duration) - float(target))
            errors.append(err)
            measured += 1
            if err <= 0.1 * float(target):
                within += 1
        speed = applied.get(str(raw["id"])) if applied else block.get("speed")
        if isinstance(speed, int | float):
            speeds.append(float(speed))
        overflow = block.get("overflow_sec")
        if isinstance(overflow, int | float) and overflow > 0:
            overflows.append(float(overflow))
    stage_times = {
        row.stage: row.elapsed_sec
        for row in db.scalars(select(JobStage).where(JobStage.job_id == job.id)).all()
        # Khâu mix đang được nhập vẫn là running (orchestrator đổi done sau khi nhập) nhưng đã có elapsed_sec.
        if row.status == StageStatus.DONE or row.stage == StageName.MIX.value
    }
    loudness_target = DEFAULT_LOUDNESS_LUFS
    try:
        from app.core.job_options import pipeline_config

        params = ((pipeline_config().get("stages") or {}).get("mix") or {}).get("params") or {}
        if isinstance(params.get("loudnorm_i"), int | float):
            loudness_target = float(params["loudnorm_i"])
    except Exception:
        logger.warning("Không đọc được loudnorm_i của khâu mix, dùng %s", DEFAULT_LOUDNESS_LUFS)
    integrated = outputs.get("loudness_lufs")
    tts_options = options.get("tts") or {}
    mode = tts_options.get("duration_mode")
    adapter = outputs.get("tts_adapter") or tts_options.get("adapter")
    return {
        "system": f"{adapter}_m{mode}" if adapter and mode else None,
        "duration_mode": mode,
        "segments": segments_with_tts,
        "stages": {stage.value: stage_times.get(stage.value) for stage in STAGE_ORDER},
        "duration": {
            "mean_abs_error": round(sum(errors) / len(errors), 4) if errors else None,
            "p95_abs_error": round(_percentile(errors, 0.95), 4) if errors else None,
            "within_10_percent": round(within / measured, 4) if measured else None,
            "max_atempo": max_atempo,
            "max_total_speedup": DEFAULT_MAX_TOTAL_SPEEDUP,
            "atempo_applied": sum(1 for speed in speeds if speed > 1.0 + 1e-6),
            "over_max_atempo": round(len(overflows) / segments_with_tts, 4) if segments_with_tts else None,
            "overflow_sec_mean": round(sum(overflows) / len(overflows), 4) if overflows else None,
            "atempo_slowed": sum(1 for speed in speeds if speed < 1.0 - 1e-6),
            "end_error_mean": round(sum(end_errors) / len(end_errors), 4) if end_errors else None,
            "end_error_abs_mean": (
                round(sum(abs(e) for e in end_errors) / len(end_errors), 4) if end_errors else None
            ),
            "end_within_200ms": (
                round(sum(1 for e in end_errors if abs(e) <= 0.2) / len(end_errors), 4) if end_errors else None
            ),
        },
        "speed": {
            "min": round(min(speeds), 4) if speeds else None,
            "max": round(max(speeds), 4) if speeds else None,
            "mean": round(sum(speeds) / len(speeds), 4) if speeds else None,
        },
        "loudness": {
            "target_lufs": loudness_target,
            "integrated_lufs": float(integrated) if isinstance(integrated, int | float) else None,
        },
        "address": {
            "term_adherence": round((translated - mismatch) / translated, 4) if translated else None,
            "mismatch_segments": mismatch,
        },
    }


def _import_mix(db: Session, job: Job, doc: Mapping[str, Any]) -> list[int]:
    outputs = doc.get("outputs")
    if not isinstance(outputs, Mapping):
        raise JobImportError("Khâu mix không ghi outputs", [{"field": "outputs", "issue": "thiếu"}])
    run_no = int(outputs.get("run_no") or job.run_no)
    if run_no != job.run_no:
        # outputs còn lại của lượt trước (khâu mix không ghi đè): không nhận làm kết quả của lượt này.
        raise JobImportError(
            "outputs của job.json không thuộc lượt đang chạy",
            [{"field": "outputs.run_no", "issue": f"{run_no} khác run_no {job.run_no} của job"}],
        )
    tts_adapter = str(outputs.get("tts_adapter") or (job.options.get("tts") or {}).get("adapter"))
    produced: list[tuple[OutputKind, str, str]] = []
    if isinstance(outputs.get("video"), str):
        produced.append((OutputKind.VIDEO, str(outputs["video"]), MIME_MP4))
    if isinstance(outputs.get("dubbed_audio"), str):
        produced.append((OutputKind.DUBBED_AUDIO, str(outputs["dubbed_audio"]), MIME_WAV))
    issues: list[dict[str, str]] = []
    for kind, rel, mime in produced:
        try:
            path = storage.resolve_in_job(job.id, rel)
        except ValueError:
            issues.append({"field": f"outputs.{kind.value}", "issue": "đường dẫn nằm ngoài thư mục job"})
            continue
        if not path.is_file():
            issues.append({"field": f"outputs.{kind.value}", "issue": f"không có file {rel}"})
            continue
        _put_output(db, job, run_no, kind, rel, mime, tts_adapter, path)
    if issues or not produced:
        raise JobImportError("Khâu mix không tạo đủ file", issues or [{"field": "outputs", "issue": "rỗng"}])
    # Bản xem trước 480p cho trình phát web: tiện ích; thiếu hay hỏng thì bỏ dòng preview (web dùng video đủ).
    has_video = isinstance(outputs.get("video"), str)
    preview = outputs.get("preview") if has_video else None
    _sync_preview_row(db, job, run_no, str(preview) if isinstance(preview, str) else None, tts_adapter)
    # Bản có phụ đề Việt trong hình để chọn lúc tải về (docs/adr/1037): cũng là tiện ích như bản xem trước.
    subtitled = outputs.get("video_subtitled") if has_video else None
    _sync_optional_row(
        db,
        job,
        run_no,
        OutputKind.VIDEO_SUBTITLED,
        str(subtitled) if isinstance(subtitled, str) else None,
        tts_adapter,
    )
    rows = {seg.idx: seg for seg in _segments(db, job.id)}
    changed: list[int] = []
    for raw in doc.get("segments") or []:
        seg = rows.get(int(raw["id"]))
        block = raw.get("tts")
        if seg is None or not isinstance(block, Mapping) or not seg.tts_audio:
            continue
        before = (seg.tts_speed, seg.tts_overflow_sec)
        if isinstance(block.get("speed"), int | float):
            seg.tts_speed = float(block["speed"])
        if isinstance(block.get("overflow_sec"), int | float):
            seg.tts_overflow_sec = float(block["overflow_sec"])
        meta = {key: value for key, value in block.items() if key not in _TTS_COLUMNS}
        if meta:
            seg.tts_meta = {**(seg.tts_meta or {}), **meta}
        if before != (seg.tts_speed, seg.tts_overflow_sec):
            _bump(seg)
            changed.append(seg.idx)
    job.outputs_stale = False
    data = _mix_metrics(db, job, doc, outputs)
    metrics = db.get(JobMetrics, (job.id, run_no))
    if metrics is None:
        db.add(JobMetrics(job_id=job.id, run_no=run_no, tts_adapter=tts_adapter, data=data))
    else:
        metrics.tts_adapter = tts_adapter
        metrics.data = {**(metrics.data or {}), **data}
        metrics.computed_at = utcnow()
    db.flush()
    return changed


def _put_output(
    db: Session,
    job: Job,
    run_no: int,
    kind: OutputKind,
    rel: str,
    mime: str,
    tts_adapter: str,
    path: Path,
) -> Output:
    row = db.get(Output, (job.id, run_no, kind.value))
    if row is None:
        row = Output(job_id=job.id, run_no=run_no, kind=kind.value)
        db.add(row)
    row.path = rel
    row.tts_adapter = tts_adapter
    row.mime = mime
    row.size_bytes = path.stat().st_size
    row.duration = job.duration
    row.created_at = utcnow()
    return row


def _sync_preview_row(db: Session, job: Job, run_no: int, rel: str | None, tts_adapter: str) -> bool:
    """Dòng outputs kind preview của lượt run_no theo file thật: có file thì thêm hoặc cập nhật, không thì xoá
    dòng cũ (lần trộn lại cùng lượt đã tắt preview). Trả True khi lượt có bản xem trước."""
    return _sync_optional_row(db, job, run_no, OutputKind.PREVIEW, rel, tts_adapter)


def _sync_optional_row(
    db: Session, job: Job, run_no: int, kind: OutputKind, rel: str | None, tts_adapter: str
) -> bool:
    """Dòng outputs MP4 không bắt buộc của lượt run_no (preview, video_subtitled) theo file thật: có file thì
    thêm hoặc cập nhật, không thì xoá dòng cũ. Trả True khi lượt có file."""
    path: Path | None = None
    if rel is not None:
        try:
            path = storage.resolve_in_job(job.id, rel)
        except ValueError:
            logger.warning("%s: outputs.%s %s nằm ngoài thư mục job, bỏ qua", job.id, kind.value, rel)
        if path is not None and not path.is_file():
            logger.warning("%s: không có file %s %s, bỏ qua", job.id, kind.value, rel)
            path = None
    if path is None or rel is None:
        row = db.get(Output, (job.id, run_no, kind.value))
        if row is not None:
            db.delete(row)
        return False
    _put_output(db, job, run_no, kind, rel, MIME_MP4, tts_adapter, path)
    return True


def sync_previews(db: Session, job: Job) -> dict[str, Any]:
    """Nhập bản xem trước đã có trên đĩa vào CSDL (job cũ được tạo bản xem trước sau, xem app.core.previews):

    - mỗi lượt có dòng outputs video: dòng preview theo output/r{n}/preview.mp4 (thêm, cập nhật, hoặc xoá khi
      không còn file), tts_adapter lấy theo dòng video;
    - media_info.audio.source_preview theo input/source_preview.mp4 (null khi không có).

    Trả {"preview_runs": [n...], "source_preview": bool}. Không commit."""
    videos = db.scalars(
        select(Output).where(Output.job_id == job.id, Output.kind == OutputKind.VIDEO.value)
    ).all()
    runs: list[int] = []
    for video in sorted(videos, key=lambda row: row.run_no):
        rel = storage.output_preview_rel(video.run_no)
        if _sync_preview_row(db, job, video.run_no, rel, video.tts_adapter):
            runs.append(video.run_no)
    has_source_preview = bool(job.has_video) and storage.source_preview_path(job.id).is_file()
    media = dict(job.media_info or {})
    audio = dict(media.get("audio") or {}) if isinstance(media.get("audio"), Mapping) else {}
    if audio or has_source_preview:
        audio["source_preview"] = storage.source_preview_rel() if has_source_preview else None
        media["audio"] = audio
        job.media_info = media
    db.flush()
    return {"preview_runs": runs, "source_preview": has_source_preview}


def import_job_json(db: Session, job_id: str, stage: StageName) -> ImportSummary:
    """Runner gọi sau khi khâu thoát mã 0: đọc job.json, kiểm schema (lỗi thì ném ValueError có danh sách
    {field, issue}; runner coi là STAGE_FAILED), rồi chỉ nhập phần khâu đó ghi:

    - extract: jobs.duration, has_video, media_info (audio.source_16k, source_44k, thumbnail, source_preview).
    - separate: không có trường CSDL (stems/vocals.wav, stems/bgm.wav kiểm tồn tại).
    - asr: dựng lại segments (idx từ 1, start, end, text, words, asr_confidence), xoá speaker, vi, tts cũ;
      jobs.detected_lang, detected_lang_prob khi source_lang auto.
    - diarize: speakers (label, name mặc định “Nhân vật n+1”, voice_mode/voice_id theo default_voice, ref_*,
      gender gợi ý, segment_count, total_speech) và segments.speaker_label, speaker_source,
      speaker_confidence, speaker_reason, speaker_conflict; xoá job_address_matrix cũ khi dựng lại nhân vật;
      câu diarize tách ra (id mới) được thêm, câu bị tách hoặc gộp đổi mốc và bỏ bản dịch, giọng cũ, câu không
      còn thì xoá; câu không lời nhận keep_original, keep_original_by của file (trừ câu người dùng đã quyết).
    - translate: vi (trừ câu giữ), vi_phrases, vi_max_chars, vi_max_syllables, vi_min_syllables,
      address_mismatch, vi_stale=false, vi_matrix_version; tts_stale cho câu đã có giọng mà vi đổi.
    - tts: khối tts (tts_status done, tts_audio, duration, target_duration, duration_mode, seed, hash,
      adapter, pre_speed, overflow_sec, tts_meta), tts_stale=false.
    - mix: tts_speed theo atempo thực dùng, overflow; dòng outputs (video, dubbed_audio, và preview khi có bản
      xem trước 480p) của run_no kèm tts_adapter, outputs_stale=false; job_metrics phần thời gian và sai lệch
      thời lượng.
    Mọi câu đổi được tăng version; jobs.data_version và json_version đặt bằng nhau sau khi nhập. Không commit.
    """
    job = db.get(Job, job_id)
    if job is None:
        raise ApiError("JOB_NOT_FOUND")
    stage = StageName(stage)
    doc = _load_validated(job_id)
    changed: list[int] = []
    mismatch: int | None = None
    matrix_changed = False
    if stage == StageName.EXTRACT:
        _import_extract(job, doc)
    elif stage == StageName.SEPARATE:
        _import_separate(job)
    elif stage == StageName.ASR:
        changed = _import_asr(db, job, doc)
    elif stage == StageName.DIARIZE:
        changed = _import_diarize(db, job, doc)
    elif stage == StageName.TRANSLATE:
        _import_story(db, job, doc)
        matrix_changed = _import_translate_matrix(db, job, doc)
        changed, mismatch = _import_translate(db, job, doc)
    elif stage == StageName.TTS:
        changed = _import_tts(db, job, doc)
    elif stage == StageName.MIX:
        changed = _import_mix(db, job, doc)
    job.data_version = max(job.data_version or 0, job.json_version or 0)
    job.json_version = job.data_version
    db.flush()
    segments = len(_segments(db, job_id))
    speakers = len(_speakers(db, job_id))
    return ImportSummary(
        segments=segments,
        speakers=speakers,
        changed_segments=tuple(changed),
        address_mismatch=mismatch,
        matrix_changed=matrix_changed,
    )


# =====================================================================================================
# Nhập kết quả tác vụ lẻ
# =====================================================================================================
def _import_address_suggest(db: Session, job: Job, doc: Mapping[str, Any]) -> list[int]:
    rows = {seg.idx: seg for seg in _segments(db, job.id)}
    for raw in doc.get("segments") or []:
        seg = rows.get(int(raw["id"]))
        if seg is None:
            continue
        addressee = raw.get("addressee") if isinstance(raw.get("addressee"), str) else None
        if addressee != seg.addressee:
            seg.addressee = addressee
            _bump(seg)
    speakers_doc = doc.get("speakers") or {}
    for sp in _speakers(db, job.id):
        data = speakers_doc.get(sp.label)
        if isinstance(data, Mapping) and "relation" in data:
            relation = data.get("relation")
            sp.relation = keep_user_gender(
                dict(sp.relation) if sp.relation else None,
                dict(relation) if isinstance(relation, Mapping) else None,
            )
    file_matrix = doc.get("address_matrix") if isinstance(doc.get("address_matrix"), Mapping) else None
    matrix = db.get(JobAddressMatrix, job.id)
    if file_matrix is None:
        raise JobImportError(
            "address_suggest không ghi address_matrix", [{"field": "address_matrix", "issue": "thiếu"}]
        )
    old_cells = {
        (label_of(str(cell.get("from"))), label_of(str(cell.get("to")))): cell
        for cell in (matrix.cells if matrix is not None else []) or []
        if isinstance(cell, Mapping)
    }
    cells: list[dict[str, Any]] = []
    for raw_cell in file_matrix.get("cells") or []:
        key = (label_of(str(raw_cell["from"])), label_of(str(raw_cell["to"])))
        suggested = raw_cell.get("suggested_term", raw_cell.get("term"))
        cell = {
            "from": key[0],
            "to": key[1],
            "term": raw_cell.get("term"),
            "suggested_term": suggested,
            "edited": bool(raw_cell.get("edited", False)),
            "line_count": int(raw_cell.get("line_count") or 0),
        }
        old = old_cells.get(key)
        if old is not None and old.get("edited") and isinstance(old.get("term"), str) and old["term"].strip():
            cell["term"] = old["term"]
            cell["edited"] = old["term"] != suggested
        cells.append(cell)
    suggested_self = {
        label_of(str(k)): str(v)
        for k, v in (file_matrix.get("suggested_self_terms") or file_matrix.get("self_terms") or {}).items()
    }
    self_terms = {label_of(str(k)): str(v) for k, v in (file_matrix.get("self_terms") or {}).items()}
    if matrix is not None:
        old_suggested = {label_of(str(k)): v for k, v in (matrix.suggested_self_terms or {}).items()}
        for label, value in (matrix.self_terms or {}).items():
            key = label_of(str(label))
            if isinstance(value, str) and value.strip() and old_suggested and value != old_suggested.get(key):
                self_terms[key] = value
    version = file_matrix.get("version")
    if matrix is None:
        matrix = JobAddressMatrix(
            job_id=job.id, status=MatrixStatus.READY.value, version=1, self_terms={}, cells=[]
        )
        db.add(matrix)
    matrix.status = MatrixStatus.READY.value
    matrix.cells = cells
    matrix.self_terms = self_terms
    matrix.suggested_self_terms = suggested_self
    if isinstance(version, int) and version >= (matrix.version or 1):
        matrix.version = version
    matrix.approved_version = None
    matrix.approved_at = None
    db.flush()
    return []


def import_task_results(
    db: Session, job_id: str, action: TaskAction, segment_idxs: Collection[int]
) -> ImportSummary:
    """Nhập kết quả tác vụ lẻ từ job.json, chỉ cho các câu segment_idxs, không ghi đè sửa khác: retranslate và
    shorten: vi, vi_phrases, translation (stale false, matrix_version), flags.address_mismatch,
    vi_edited=false (trừ câu readdress của retranslate, giữ như file), tts_stale=true nếu câu đã có giọng;
    synthesize: khối tts (status done, stale false);
    address_suggest: segments.addressee, speakers.relation, job_address_matrix (status ready, cells và
    suggested_self_terms mới; ô edited=true và tự xưng đã sửa tay được giữ, chỉ suggested_term và line_count
    đổi). Câu đổi tăng version. Không commit."""
    job = db.get(Job, job_id)
    if job is None:
        raise ApiError("JOB_NOT_FOUND")
    action = TaskAction(action)
    doc = _load_validated(job_id)
    wanted = {int(idx) for idx in segment_idxs}
    rows = {seg.idx: seg for seg in _segments(db, job_id)}
    by_id = {int(raw["id"]): raw for raw in doc.get("segments") or [] if isinstance(raw, Mapping)}
    changed: list[int] = []
    if action in (TaskAction.RETRANSLATE, TaskAction.SHORTEN):
        for idx in sorted(wanted):
            seg, raw = rows.get(idx), by_id.get(idx)
            if seg is None or raw is None or not isinstance(raw.get("vi"), str):
                continue
            translation = raw.get("translation") if isinstance(raw.get("translation"), Mapping) else {}
            vi_changed = raw["vi"] != seg.vi
            _apply_keep_original(seg, raw)
            _apply_review(seg, raw)
            seg.vi = raw["vi"]
            seg.vi_phrases = _vi_phrases(raw)
            # retranslate readdress (docs/adr/1033) giữ vi_edited=true của câu sửa tay; dịch lại thì false.
            seg.vi_edited = action == TaskAction.RETRANSLATE and bool(raw.get("vi_edited")) and seg.vi_edited
            seg.vi_stale = bool(translation.get("stale", False))
            matrix_version = translation.get("matrix_version")
            if isinstance(matrix_version, int):
                seg.vi_matrix_version = matrix_version
            if isinstance(raw.get("vi_max_chars"), int):
                seg.vi_max_chars = raw["vi_max_chars"]
            _apply_syllable_budget(seg, raw)
            seg.address_mismatch = _flag(raw, "address_mismatch")
            if seg.tts_audio and (vi_changed or bool(raw.get("tts_stale"))):
                seg.tts_stale = True
            _bump(seg)
            changed.append(idx)
    elif action == TaskAction.SYNTHESIZE:
        for idx in sorted(wanted):
            seg, raw = rows.get(idx), by_id.get(idx)
            block = raw.get("tts") if raw is not None else None
            if seg is None or not isinstance(block, Mapping):
                continue
            _apply_tts_block(seg, block)
            seg.tts_stale = False
            _bump(seg)
            changed.append(idx)
    elif action == TaskAction.ADDRESS_SUGGEST:
        _import_story(db, job, doc)
        changed = _import_address_suggest(db, job, doc)
    if changed or action == TaskAction.ADDRESS_SUGGEST:
        # CSDL đã khớp file cho các câu này nhưng có thể có sửa khác chưa xuất: lần chạy sau xuất lại.
        job.data_version = (job.data_version or 0) + 1
    db.flush()
    return ImportSummary(
        segments=len(rows),
        speakers=len(_speakers(db, job_id)),
        changed_segments=tuple(changed),
    )


def task_params_key(idx: int) -> str:
    """Khoá của task_params trong job.json: seg_00012."""
    return segment_id(idx)
