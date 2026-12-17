"""Câu nói theo cụm (docs/adr/1016) và gán người nói có LLM đọc kịch bản (docs/adr/1017): cột mới của segments
(migration 0009), đồng bộ job.json (xuất, nhập diarize, translate, retranslate), API (trường người nói, cờ
speaker_conflict, lọc), sửa lời bỏ vi_phrases, đổi người nói ghi speaker_source user; khối tts có pieces,
split_mode, mix_gain_db đi qua tts_meta."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, inspect, text
from sqlalchemy.exc import IntegrityError

from app.core import jobfile_sync as sync
from app.core import storage
from app.core.enums import StageName, TaskAction
from app.db.models import Job, Segment
from app.db.session import session_scope
from tests.review_support import seed_review_job, stream_events

pytestmark = pytest.mark.usefixtures("redis_client")

REASON = "Câu đáp lời Lão Trương ở câu trước"


@pytest.fixture
def owner(make_user: Callable[..., Any], client: TestClient, login_user: Callable[..., str]) -> Any:
    account = make_user()
    login_user(client, account)
    return account


def _segments_url(job_id: str, suffix: str = "") -> str:
    return f"/api/v1/jobs/{job_id}/segments{suffix}"


def _speakers_url(job_id: str, suffix: str = "") -> str:
    return f"/api/v1/jobs/{job_id}/speakers{suffix}"


def _export(job_id: str, stage: StageName | TaskAction) -> dict[str, Any]:
    with session_scope() as db:
        sync.export_job_json(db, job_id, stage, force=True)
    return json.loads(storage.job_json_path(job_id).read_text(encoding="utf-8"))


def _write(job_id: str, doc: dict[str, Any]) -> None:
    storage.job_json_path(job_id).write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")


def _set(job_id: str, idx: int, **values: Any) -> None:
    with session_scope() as db:
        seg = db.get(Segment, (job_id, idx))
        assert seg is not None
        for key, value in values.items():
            setattr(seg, key, value)


def _row(job_id: str, idx: int) -> Segment | None:
    with session_scope() as db:
        seg = db.get(Segment, (job_id, idx))
        if seg is not None:
            db.expunge(seg)
        return seg


# ---- migration ----
def test_migration_adds_columns(owner_engine: Engine) -> None:
    columns = {col["name"]: col for col in inspect(owner_engine).get_columns("segments")}
    for name in ("vi_phrases", "speaker_source", "speaker_confidence", "speaker_reason"):
        assert columns[name]["nullable"] is True, name
    assert columns["speaker_conflict"]["nullable"] is False
    assert "false" in str(columns["speaker_conflict"]["default"]).lower()
    assert "jsonb" in str(columns["vi_phrases"]["type"]).lower()
    checks = {ck["name"]: ck["sqltext"] for ck in inspect(owner_engine).get_check_constraints("segments")}
    assert "acoustic" in checks["ck_segments_speaker_source"]


def test_defaults_and_check(owner: Any, make_job: Callable[..., str]) -> None:
    job_id = seed_review_job(make_job, owner, with_audio=False, with_refs=False, with_tts=False)
    seg = _row(job_id, 1)
    assert seg is not None and seg.vi_phrases is None and seg.speaker_source is None
    assert seg.speaker_conflict is False and seg.speaker_confidence is None and seg.speaker_reason is None
    with pytest.raises(IntegrityError), session_scope() as db:
        db.execute(
            text("UPDATE segments SET speaker_source = 'robot' WHERE job_id = :j AND idx = 1"), {"j": job_id}
        )


# ---- xuất job.json ----
def test_export_writes_new_fields_and_keeps_attribution(owner: Any, make_job: Callable[..., str]) -> None:
    job_id = seed_review_job(make_job, owner, with_tts=False)
    _set(
        job_id,
        1,
        vi_phrases=["Sao giờ", "anh mới tới?"],
        speaker_source="acoustic",
        speaker_confidence=0.93,
        speaker_conflict=True,
        speaker_reason=REASON,
    )
    doc = _export(job_id, StageName.TTS)
    by_id = {seg["id"]: seg for seg in doc["segments"]}
    first = by_id[1]
    assert first["vi_phrases"] == ["Sao giờ", "anh mới tới?"]
    assert first["speaker_source"] == "acoustic" and first["speaker_confidence"] == 0.93
    assert first["speaker_reason"] == REASON and first["flags"]["speaker_conflict"] is True
    # vi_phrases null thì không xuất; cờ luôn có.
    assert "vi_phrases" not in by_id[2] and by_id[2]["speaker_source"] is None
    assert by_id[2]["flags"]["speaker_conflict"] is False
    # Khối attribution của khâu diarize không có cột: lần xuất sau vẫn giữ.
    doc["attribution"] = {"version": 1, "adapter": "qwen25_hf", "units": 9, "conflicts": 1}
    _write(job_id, doc)
    again = _export(job_id, StageName.TTS)
    assert again["attribution"] == {"version": 1, "adapter": "qwen25_hf", "units": 9, "conflicts": 1}
    # Bản export công khai không có trường nội bộ.
    with session_scope() as db:
        job = db.get(Job, job_id)
        assert job is not None
        public = sync.build_job_document(db, job, for_export=True)
    public_first = next(seg for seg in public["segments"] if seg["id"] == 1)
    assert "vi_phrases" not in public_first and "flags" not in public_first


# ---- nhập diarize ----
def test_import_diarize_speaker_fields_and_keep_original(owner: Any, make_job: Callable[..., str]) -> None:
    job_id = seed_review_job(make_job, owner, with_tts=False)
    _set(job_id, 1, vi_phrases=["Sao giờ", "anh mới tới?"])
    _set(job_id, 3, vi_phrases=["Vào", "đi."])
    _set(job_id, 5, keep_original=False, keep_original_by="user")  # người dùng đã muốn dịch câu này
    doc = _export(job_id, StageName.DIARIZE)
    by_id = {seg["id"]: seg for seg in doc["segments"]}
    # Câu 1: LLM chỉ thêm dấu câu, âm học chắc nhưng LLM cho là người khác.
    by_id[1].update(
        text="你怎么现在才来！", speaker_source="acoustic", speaker_confidence=0.93, speaker_reason=REASON
    )
    by_id[1]["flags"] = {"overlap": False, "speaker_conflict": True}
    # Câu 2: LLM quyết người nói (âm học yếu).
    by_id[2].update(speaker="SPK_0", speaker_source="llm", speaker_confidence=0.71, speaker_reason="Hỏi lại")
    # Câu 3 bị tách: phần đầu giữ id 3, phần sau (tiếng cười) thành câu mới 7.
    head = {
        "id": 3,
        "start": 8.0,
        "end": 10.0,
        "text": "快进来",
        "words": [{"w": "快进", "start": 8.0, "end": 8.6}],
        "asr_confidence": 0.9,
        "speaker": "SPK_0",
        "addressee": None,
        "speaker_source": "acoustic",
        "speaker_confidence": 0.88,
        "flags": {"speaker_conflict": False},
    }
    laugh = {
        "id": 7,
        "start": 10.2,
        "end": 11.8,
        "text": "哈哈哈",
        "words": [],
        "speaker": "SPK_1",
        "addressee": None,
        "speaker_source": "acoustic",
        "speaker_confidence": 0.6,
        "keep_original": True,
        "keep_original_by": "llm",
        "flags": {"speaker_conflict": False},
    }
    # Câu 4 không đổi mốc nhưng là tiếng cười; câu 5 người dùng đã quyết dịch; câu 6 bị gộp mất.
    by_id[4].update(keep_original=True, keep_original_by="rule", speaker_source="acoustic")
    by_id[5].update(keep_original=True, keep_original_by="llm", speaker_source="acoustic")
    doc["segments"] = [by_id[1], by_id[2], head, laugh, by_id[4], by_id[5]]
    doc["attribution"] = {"version": 1, "units": 8, "conflicts": 1, "nonverbal_units": 1}
    _write(job_id, doc)
    with session_scope() as db:
        summary = sync.import_job_json(db, job_id, StageName.DIARIZE)
        assert summary.segments == 6 and set(summary.changed_segments) == {1, 2, 3, 4, 5, 7}

    seg1 = _row(job_id, 1)
    assert seg1 is not None and seg1.text == "你怎么现在才来！"
    # Chỉ khác dấu câu: không coi là tách, bản dịch và cách chia cụm giữ nguyên.
    assert seg1.vi == "Sao giờ anh mới tới?" and seg1.vi_phrases == ["Sao giờ", "anh mới tới?"]
    assert seg1.speaker_source == "acoustic" and seg1.speaker_confidence == 0.93
    assert seg1.speaker_conflict is True and seg1.speaker_reason == REASON
    seg2 = _row(job_id, 2)
    assert seg2 is not None and seg2.speaker_label == "SPK_0" and seg2.speaker_source == "llm"
    assert seg2.speaker_conflict is False and seg2.speaker_reason == "Hỏi lại"
    seg3 = _row(job_id, 3)
    assert seg3 is not None and seg3.end_sec == 10.0 and seg3.vi is None and seg3.vi_phrases is None
    assert seg3.keep_original is False and seg3.speaker_source == "acoustic" and seg3.speaker_reason is None
    seg7 = _row(job_id, 7)
    assert seg7 is not None and seg7.keep_original is True and seg7.keep_original_by == "llm"
    assert seg7.speaker_source == "acoustic" and seg7.speaker_confidence == 0.6 and seg7.version == 1
    seg4 = _row(job_id, 4)
    assert seg4 is not None and seg4.keep_original is True and seg4.keep_original_by == "rule"
    seg5 = _row(job_id, 5)
    assert seg5 is not None and seg5.keep_original is False and seg5.keep_original_by == "user"
    assert _row(job_id, 6) is None
    # Lần xuất sau vẫn còn khối attribution và các trường mới.
    again = {seg["id"]: seg for seg in _export(job_id, StageName.TRANSLATE)["segments"]}
    assert again[1]["flags"]["speaker_conflict"] is True and again[7]["keep_original"] is True


def test_import_diarize_split_resets_then_keeps_file_decision(
    owner: Any, make_job: Callable[..., str]
) -> None:
    """Câu bị tách mà phần giữ id là tiếng cười: bỏ bản dịch cũ rồi nhận keep_original của file."""
    job_id = seed_review_job(make_job, owner, with_tts=False)
    _set(job_id, 2, vi_phrases=["Đường kẹt xe quá,", "xin lỗi nhé."], speaker_conflict=True)
    doc = _export(job_id, StageName.DIARIZE)
    seg2 = next(seg for seg in doc["segments"] if seg["id"] == 2)
    seg2.update(
        start=4.5, end=5.5, text="啊！", words=[], vi=None, keep_original=True, keep_original_by="rule"
    )
    seg2.pop("vi_phrases", None)
    seg2["flags"] = {}
    _write(job_id, doc)
    with session_scope() as db:
        sync.import_job_json(db, job_id, StageName.DIARIZE)
    row = _row(job_id, 2)
    assert row is not None and row.end_sec == 5.5 and row.vi is None and row.vi_phrases is None
    assert row.keep_original is True and row.keep_original_by == "rule"
    # File không có trường người nói (diarize không có bước LLM): null và cờ bỏ.
    assert row.speaker_source is None and row.speaker_conflict is False


# ---- nhập translate, retranslate ----
def test_import_translate_stores_vi_phrases(owner: Any, make_job: Callable[..., str]) -> None:
    job_id = seed_review_job(make_job, owner, with_tts=False)
    _set(job_id, 2, vi_phrases=["cũ", "còn sót"])
    doc = _export(job_id, StageName.TRANSLATE)
    by_id = {seg["id"]: seg for seg in doc["segments"]}
    by_id[1]["vi_phrases"] = ["Sao giờ", "anh mới tới?"]
    by_id[2].pop("vi_phrases", None)  # câu một cụm: khâu dịch bỏ trường này
    by_id[3]["vi_phrases"] = None
    _write(job_id, doc)
    with session_scope() as db:
        summary = sync.import_job_json(db, job_id, StageName.TRANSLATE)
        assert 1 in summary.changed_segments and 2 in summary.changed_segments
    seg1, seg2, seg3 = _row(job_id, 1), _row(job_id, 2), _row(job_id, 3)
    assert seg1 is not None and seg1.vi_phrases == ["Sao giờ", "anh mới tới?"]
    assert seg2 is not None and seg2.vi_phrases is None
    assert seg3 is not None and seg3.vi_phrases is None


@pytest.mark.parametrize("action", [TaskAction.RETRANSLATE, TaskAction.SHORTEN])
def test_import_task_results_store_vi_phrases(
    owner: Any, make_job: Callable[..., str], action: TaskAction
) -> None:
    job_id = seed_review_job(make_job, owner, with_tts=False)
    _set(job_id, 3, vi_phrases=["cũ", "còn sót"])
    doc = _export(job_id, action)
    by_id = {seg["id"]: seg for seg in doc["segments"]}
    by_id[1].update(vi="Sao bây giờ anh mới tới?", vi_phrases=["Sao bây giờ", "anh mới tới?"])
    by_id[3].update(vi="Mời vào.", vi_phrases=None)
    _write(job_id, doc)
    with session_scope() as db:
        sync.import_task_results(db, job_id, action, [1, 3])
    seg1, seg3 = _row(job_id, 1), _row(job_id, 3)
    assert seg1 is not None and seg1.vi == "Sao bây giờ anh mới tới?"
    assert seg1.vi_phrases == ["Sao bây giờ", "anh mới tới?"]
    assert seg3 is not None and seg3.vi == "Mời vào." and seg3.vi_phrases is None


# ---- khối tts đi qua tts_meta ----
def test_tts_pieces_round_trip_through_tts_meta(owner: Any, make_job: Callable[..., str]) -> None:
    job_id = seed_review_job(make_job, owner, with_tts=True)
    doc = _export(job_id, StageName.TTS)
    pieces = [
        {"start": 1.0, "end": 2.0, "file_start": 0.0, "file_end": 1.1, "text": "Sao giờ"},
        {"start": 2.4, "end": 3.6, "file_start": 1.2, "file_end": 2.4, "text": "anh mới tới?"},
    ]
    seg1 = next(seg for seg in doc["segments"] if seg["id"] == 1)
    seg1["tts"] = {
        "audio": "tts/1.wav",
        "duration": 2.4,
        "target_duration": 3.0,
        "duration_mode": 2,
        "hash": "abc123",
        "pieces": pieces,
        "split_mode": "silence",
        "mix_gain_db": -1.5,
    }
    _write(job_id, doc)
    with session_scope() as db:
        sync.import_job_json(db, job_id, StageName.TTS)
    row = _row(job_id, 1)
    assert row is not None and row.tts_meta is not None
    assert row.tts_meta["pieces"] == pieces and row.tts_meta["split_mode"] == "silence"
    assert row.tts_meta["mix_gain_db"] == -1.5
    again = next(seg for seg in _export(job_id, StageName.MIX)["segments"] if seg["id"] == 1)
    assert again["tts"]["pieces"] == pieces and again["tts"]["split_mode"] == "silence"
    assert again["tts"]["mix_gain_db"] == -1.5 and again["tts"]["hash"] == "abc123"


# ---- API ----
def test_api_exposes_speaker_fields_and_flag(
    client: TestClient, owner: Any, make_job: Callable[..., str]
) -> None:
    job_id = seed_review_job(make_job, owner, with_tts=False)
    _set(
        job_id,
        1,
        speaker_source="acoustic",
        speaker_confidence=0.93,
        speaker_conflict=True,
        speaker_reason=REASON,
    )
    _set(job_id, 2, speaker_source="llm", speaker_confidence=0.71)
    # Câu giữ tiếng gốc phát giọng thật của diễn viên: không cần duyệt người nói.
    _set(job_id, 3, speaker_conflict=True, keep_original=True, keep_original_by="llm", vi=None)
    items = {item["id"]: item for item in client.get(_segments_url(job_id)).json()["items"]}
    first = items["seg_00001"]
    assert first["speaker_source"] == "acoustic" and first["speaker_confidence"] == 0.93
    assert first["speaker_reason"] == REASON and first["flags"]["speaker_conflict"] is True
    assert (
        items["seg_00002"]["speaker_source"] == "llm"
        and items["seg_00002"]["flags"]["speaker_conflict"] is False
    )
    assert items["seg_00003"]["flags"]["speaker_conflict"] is False
    assert items["seg_00004"]["speaker_source"] is None and items["seg_00004"]["speaker_reason"] is None
    filtered = client.get(_segments_url(job_id), params={"flag": "speaker_conflict"}).json()["items"]
    assert [item["id"] for item in filtered] == ["seg_00001"]
    one = client.get(_segments_url(job_id, "/seg_00001")).json()
    assert one["flags"]["speaker_conflict"] is True and one["speaker_reason"] == REASON


def test_patch_vi_clears_vi_phrases(client: TestClient, owner: Any, make_job: Callable[..., str]) -> None:
    job_id = seed_review_job(make_job, owner, with_tts=False)
    _set(job_id, 1, vi_phrases=["Sao giờ", "anh mới tới?"])
    _set(job_id, 2, vi_phrases=["Đường kẹt xe quá,", "xin lỗi nhé."])
    # Gửi lại đúng lời cũ: cách chia cụm vẫn đúng.
    same = client.patch(
        _segments_url(job_id, "/seg_00002"), json={"vi": "Đường kẹt xe quá, xin lỗi nhé.", "version": 1}
    )
    assert same.status_code == 200, same.text
    seg2 = _row(job_id, 2)
    assert seg2 is not None and seg2.vi_phrases == ["Đường kẹt xe quá,", "xin lỗi nhé."]
    res = client.patch(
        _segments_url(job_id, "/seg_00001"), json={"vi": "Sao giờ này anh mới tới?", "version": 1}
    )
    assert res.status_code == 200, res.text
    seg1 = _row(job_id, 1)
    assert seg1 is not None and seg1.vi == "Sao giờ này anh mới tới?" and seg1.vi_phrases is None
    # Giữ tiếng gốc cũng bỏ lời và cách chia cụm.
    _set(job_id, 2, vi_phrases=["Đường kẹt xe quá,", "xin lỗi nhé."])
    current = client.get(_segments_url(job_id, "/seg_00002")).json()
    res = client.patch(
        _segments_url(job_id, "/seg_00002"), json={"keep_original": True, "version": current["version"]}
    )
    assert res.status_code == 200, res.text
    seg2 = _row(job_id, 2)
    assert seg2 is not None and seg2.vi is None and seg2.vi_phrases is None


def test_assign_and_split_set_speaker_source_user(
    client: TestClient, owner: Any, make_job: Callable[..., str], redis_client: Any
) -> None:
    job_id = seed_review_job(make_job, owner)
    _set(
        job_id,
        4,
        speaker_source="acoustic",
        speaker_confidence=0.95,
        speaker_conflict=True,
        speaker_reason=REASON,
    )
    _set(job_id, 2, speaker_source="llm", speaker_confidence=0.7, speaker_reason="Hỏi lại")
    res = client.post(_speakers_url(job_id, "/spk_0/assign"), json={"segment_ids": ["seg_00004"]})
    assert res.status_code == 200, res.text
    seg4 = _row(job_id, 4)
    assert seg4 is not None and seg4.speaker_label == "SPK_0" and seg4.speaker_source == "user"
    assert seg4.speaker_conflict is False and seg4.speaker_reason is None and seg4.speaker_confidence is None
    event = next(
        e for e in stream_events(redis_client, job_id, "segment.updated") if e["segment_id"] == "seg_00004"
    )
    assert "flags" in event["fields"] and event["segment"]["speaker_source"] == "user"
    assert event["segment"]["flags"]["speaker_conflict"] is False
    # Câu không đổi người nói giữ nguyên quyết định của máy.
    seg2 = _row(job_id, 2)
    assert seg2 is not None and seg2.speaker_source == "llm" and seg2.speaker_reason == "Hỏi lại"
    res = client.post(_speakers_url(job_id, "/split"), json={"segment_ids": ["seg_00002"]})
    assert res.status_code == 201, res.text
    seg2 = _row(job_id, 2)
    assert seg2 is not None and seg2.speaker_label == "SPK_2" and seg2.speaker_source == "user"
    assert seg2.speaker_reason is None


def test_merge_sets_speaker_source_user(client: TestClient, owner: Any, make_job: Callable[..., str]) -> None:
    job_id = seed_review_job(make_job, owner)
    _set(
        job_id,
        6,
        speaker_source="acoustic",
        speaker_confidence=0.9,
        speaker_conflict=True,
        speaker_reason=REASON,
    )
    _set(job_id, 1, speaker_source="acoustic", speaker_confidence=0.9)
    res = client.post(_speakers_url(job_id, "/merge"), json={"source_ids": ["spk_1"], "target_id": "spk_0"})
    assert res.status_code == 200, res.text
    seg6, seg1 = _row(job_id, 6), _row(job_id, 1)
    assert seg6 is not None and seg6.speaker_label == "SPK_0" and seg6.speaker_source == "user"
    assert seg6.speaker_conflict is False and seg6.speaker_reason is None
    # Câu vốn của nhân vật đích không đổi.
    assert seg1 is not None and seg1.speaker_source == "acoustic" and seg1.speaker_confidence == 0.9
