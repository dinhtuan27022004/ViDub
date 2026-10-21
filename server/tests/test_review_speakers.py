"""Router speakers: danh sách, PATCH, ref-audio (GET, PUT ba cách), merge, assign, split, confirm,
save-as-voice."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core import storage
from app.db.models import Job, JobAddressMatrix, Segment, Speaker, Task, Voice
from app.db.session import session_scope
from tests.review_support import (  # noqa: F401
    enqueued,
    gpu_online,
    make_wav,
    seed_review_job,
    stream_events,
    wav_info,
)

pytestmark = pytest.mark.usefixtures("redis_client")


@pytest.fixture
def owner(make_user: Callable[..., Any], client: TestClient, login_user: Callable[..., str]) -> Any:
    account = make_user()
    login_user(client, account)
    return account


def _url(job_id: str, suffix: str = "") -> str:
    return f"/api/v1/jobs/{job_id}/speakers{suffix}"


def _make_voice(owner_id: str | None, voice_id: str = "voice_3h8d1x7k") -> str:
    with session_scope() as db:
        db.add(
            Voice(
                id=voice_id,
                owner_id=owner_id,
                name="Giọng nam trầm",
                gender="male",
                audio_path=f"voices/{voice_id}.wav",
                duration=9.0,
                source_type="upload",
                consent_note="Đồng ý dùng trong đồ án",
            )
        )
    return voice_id


def _speaker(job_id: str, label: str) -> Speaker | None:
    with session_scope() as db:
        sp = db.get(Speaker, (job_id, label))
        if sp is not None:
            db.expunge(sp)
        return sp


# ---- GET danh sách ----
def test_list_speakers(client: TestClient, owner: Any, make_job: Callable[..., str]) -> None:
    job_id = seed_review_job(make_job, owner)
    res = client.get(_url(job_id))
    assert res.status_code == 200
    items = res.json()["items"]
    assert [item["id"] for item in items] == ["spk_0", "spk_1"]
    first, second = items
    assert first["label"] == "SPK_0" and first["name"] == "Lão Trương"
    assert first["relation"] == {"age_group": "older", "gender": "male", "role": None}
    assert first["ref"] == {
        "audio_url": f"/api/v1/jobs/{job_id}/speakers/spk_0/ref-audio",
        "spans": [{"start": 1.0, "end": 4.0}, {"start": 8.0, "end": 12.0}],
        "duration": 7.0,
        "source": "auto",
    }
    assert second["name"] == "Nhân vật 2" and second["relation"] is None
    assert second["voice_mode"] == "clone" and second["voice_id"] is None


def test_list_speakers_empty_and_ownership(
    client: TestClient,
    make_user: Callable[..., Any],
    login_user: Callable[..., str],
    make_job: Callable[..., str],
) -> None:
    other = make_user()
    job_id = seed_review_job(make_job, other)
    assert client.get(_url(job_id)).status_code == 401
    me = make_user()
    login_user(client, me)
    res = client.get(_url(job_id))
    assert res.status_code == 404 and res.json()["error"]["code"] == "JOB_NOT_FOUND"
    mine = make_job(me, status="running")
    assert client.get(_url(mine)).json() == {"items": []}


# ---- PATCH ----
def test_patch_speaker_name(
    client: TestClient, owner: Any, make_job: Callable[..., str], redis_client: Any
) -> None:
    job_id = seed_review_job(make_job, owner)
    res = client.patch(_url(job_id, "/spk_1"), json={"name": "  Cô Lan  "})
    assert res.status_code == 200
    assert res.json()["name"] == "Cô Lan" and res.json()["affected_segments"] == 0
    events = stream_events(redis_client, job_id, "speaker.updated")
    assert events[-1]["fields"] == ["name"] and events[-1]["speaker"]["name"] == "Cô Lan"
    with session_scope() as db:
        seg = db.get(Segment, (job_id, 2))
        assert seg is not None and seg.tts_stale is False


def test_patch_speaker_voice_marks_tts_stale(
    client: TestClient, owner: Any, make_job: Callable[..., str], redis_client: Any
) -> None:
    job_id = seed_review_job(make_job, owner, status="completed")
    voice_id = _make_voice(owner.id)
    res = client.patch(_url(job_id, "/spk_1"), json={"voice_mode": "voice", "voice_id": voice_id})
    assert res.status_code == 200
    body = res.json()
    assert body["voice_mode"] == "voice" and body["voice_id"] == voice_id
    assert body["affected_segments"] == 1  # chỉ câu 2 của SPK_1 có giọng
    with session_scope() as db:
        seg = db.get(Segment, (job_id, 2))
        job = db.get(Job, job_id)
        assert seg is not None and seg.tts_stale is True and seg.version == 2
        assert job is not None and job.outputs_stale is True
    assert stream_events(redis_client, job_id, "segment.updated")[0]["segment_id"] == "seg_00002"
    speaker_event = stream_events(redis_client, job_id, "speaker.updated")[-1]
    assert speaker_event["fields"] == ["voice_mode", "voice_id"] and speaker_event["affected_segments"] == 1

    back = client.patch(_url(job_id, "/spk_1"), json={"voice_mode": "clone_per_line"})
    assert back.status_code == 200
    assert back.json()["voice_mode"] == "clone_per_line" and back.json()["voice_id"] is None


def test_patch_speaker_voice_rules(
    client: TestClient, owner: Any, make_job: Callable[..., str], make_user: Callable[..., Any]
) -> None:
    job_id = seed_review_job(make_job, owner)
    builtin = _make_voice(None, "voice_b1b1b1b1")
    foreign_owner = make_user()
    foreign = _make_voice(foreign_owner.id, "voice_f0f0f0f0")
    ok = client.patch(_url(job_id, "/spk_0"), json={"voice_id": builtin})
    assert ok.status_code == 200 and ok.json()["voice_mode"] == "voice"
    unset = client.patch(_url(job_id, "/spk_0"), json={"voice_mode": "voice", "voice_id": None})
    assert unset.status_code == 200 and unset.json()["voice_id"] is None
    for voice in (foreign, "voice_zzzzzzzz"):
        res = client.patch(_url(job_id, "/spk_0"), json={"voice_mode": "voice", "voice_id": voice})
        assert res.status_code == 404 and res.json()["error"]["code"] == "VOICE_NOT_FOUND"


@pytest.mark.parametrize(
    "body",
    [{"gender": "male"}, {"voice_mode": "robot"}, {"name": ""}, {"name": "x" * 41}, {"name": None}],
)
def test_patch_speaker_validation(
    client: TestClient, owner: Any, make_job: Callable[..., str], body: dict[str, Any]
) -> None:
    job_id = seed_review_job(make_job, owner)
    res = client.patch(_url(job_id, "/spk_0"), json=body)
    assert res.status_code == 400 and res.json()["error"]["code"] == "VALIDATION_ERROR"


def test_patch_speaker_states(client: TestClient, owner: Any, make_job: Callable[..., str]) -> None:
    running = seed_review_job(make_job, owner, status="running")
    res = client.patch(_url(running, "/spk_0"), json={"name": "A"})
    assert res.status_code == 409 and res.json()["error"]["code"] == "JOB_NOT_REVIEWABLE"
    archived = seed_review_job(make_job, owner, status="completed", archived=True)
    res = client.patch(_url(archived, "/spk_0"), json={"name": "A"})
    assert res.status_code == 409 and res.json()["error"]["code"] == "JOB_ARCHIVED"
    waiting = seed_review_job(make_job, owner, status="awaiting_speakers", translated=False, matrix=None)
    assert client.patch(_url(waiting, "/spk_0"), json={"name": "A"}).status_code == 200
    for bad in ("spk_7", "SPK_0", "x"):
        res = client.patch(_url(waiting, f"/{bad}"), json={"name": "A"})
        assert res.status_code == 404 and res.json()["error"]["code"] == "SPEAKER_NOT_FOUND"


# ---- ref-audio GET ----
def test_get_ref_audio(client: TestClient, owner: Any, make_job: Callable[..., str]) -> None:
    job_id = seed_review_job(make_job, owner)
    res = client.get(_url(job_id, "/spk_0/ref-audio"))
    assert res.status_code == 200
    assert res.headers["content-type"] == "audio/wav"
    etag = res.headers["etag"]
    assert etag.startswith('"spk_0-ref-auto-')
    assert client.get(_url(job_id, "/spk_0/ref-audio"), headers={"If-None-Match": etag}).status_code == 304
    part = client.get(_url(job_id, "/spk_0/ref-audio"), headers={"Range": "bytes=10-19"})
    assert part.status_code == 206 and part.content == res.content[10:20]
    storage.ref_audio_path(job_id, "SPK_1").unlink()
    missing = client.get(_url(job_id, "/spk_1/ref-audio"))
    assert missing.status_code == 404 and missing.json()["error"]["code"] == "OUTPUT_NOT_FOUND"
    assert client.get(_url(job_id, "/spk_5/ref-audio")).json()["error"]["code"] == "SPEAKER_NOT_FOUND"


# ---- ref-audio PUT ----
def test_put_ref_audio_spans(
    client: TestClient, owner: Any, make_job: Callable[..., str], redis_client: Any
) -> None:
    job_id = seed_review_job(make_job, owner, status="completed")
    res = client.put(
        _url(job_id, "/spk_0/ref-audio"),
        json={"spans": [{"start": 1.0, "end": 4.0}, {"start": 8.5, "end": 12.0}]},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["ref"]["source"] == "manual"
    assert body["ref"]["spans"] == [{"start": 1.0, "end": 4.0}, {"start": 8.5, "end": 12.0}]
    assert abs(body["ref"]["duration"] - 6.5) < 0.05
    assert body["affected_segments"] == 1  # câu 1 của SPK_0 có giọng
    rate, duration = wav_info(storage.ref_audio_path(job_id, "SPK_0"))
    assert rate == 24_000 and abs(duration - 6.5) < 0.05
    sp = _speaker(job_id, "SPK_0")
    assert sp is not None and sp.ref_text is None  # span 2 không trùng trọn câu 3
    assert stream_events(redis_client, job_id, "speaker.updated")[-1]["fields"] == ["ref"]
    assert not list(storage.refs_dir(job_id).glob(".*"))


def test_put_ref_audio_segment_ids(client: TestClient, owner: Any, make_job: Callable[..., str]) -> None:
    job_id = seed_review_job(make_job, owner)
    res = client.put(_url(job_id, "/spk_0/ref-audio"), json={"segment_ids": ["seg_00003", "seg_00001"]})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["ref"]["spans"] == [{"start": 8.0, "end": 12.0}, {"start": 1.0, "end": 4.0}]
    sp = _speaker(job_id, "SPK_0")
    assert sp is not None and sp.ref_text == "快进来吧。 你怎么现在才来？"


def test_put_ref_audio_long_selection_is_cut_to_10s(
    client: TestClient, owner: Any, make_job: Callable[..., str]
) -> None:
    job_id = seed_review_job(make_job, owner)
    res = client.put(
        _url(job_id, "/spk_0/ref-audio"), json={"segment_ids": ["seg_00001", "seg_00003", "seg_00005"]}
    )
    assert res.status_code == 422  # 11.5 giây nhưng câu 5 chồng câu 6 của SPK_1
    assert res.json()["error"]["details"]["reason"] == "span_overlaps_other"
    res = client.put(
        _url(job_id, "/spk_0/ref-audio"),
        json={
            "spans": [{"start": 1.0, "end": 4.0}, {"start": 8.0, "end": 12.0}, {"start": 20.0, "end": 23.9}]
        },
    )
    assert res.status_code == 200, res.text
    assert abs(res.json()["ref"]["duration"] - 10.0) < 0.05
    sp = _speaker(job_id, "SPK_0")
    assert sp is not None and sp.ref_text is None


@pytest.mark.parametrize(
    ("body", "status", "reason"),
    [
        ({"spans": [{"start": 1.0, "end": 2.5}]}, 422, "duration"),
        ({"spans": [{"start": 4.0, "end": 7.5}]}, 422, "span_outside_speaker"),
        ({"segment_ids": ["seg_00002"]}, 422, "segment_other_speaker"),
        ({"segment_ids": ["seg_00099"]}, 404, None),
        ({"spans": [{"start": 1.0, "end": 4.0}], "segment_ids": ["seg_00001"]}, 400, None),
        ({}, 400, None),
        ({"spans": [{"start": 3.0, "end": 2.0}]}, 400, None),
    ],
)
def test_put_ref_audio_invalid(
    client: TestClient,
    owner: Any,
    make_job: Callable[..., str],
    body: dict[str, Any],
    status: int,
    reason: str | None,
) -> None:
    job_id = seed_review_job(make_job, owner)
    before = storage.ref_audio_path(job_id, "SPK_0").read_bytes()
    res = client.put(_url(job_id, "/spk_0/ref-audio"), json=body)
    assert res.status_code == status, res.text
    if reason:
        assert res.json()["error"]["code"] == "VOICE_SAMPLE_INVALID"
        assert res.json()["error"]["details"]["reason"] == reason
    assert storage.ref_audio_path(job_id, "SPK_0").read_bytes() == before


def test_put_ref_audio_upload(
    client: TestClient, owner: Any, make_job: Callable[..., str], tmp_path: Path
) -> None:
    job_id = seed_review_job(make_job, owner)
    sample = make_wav(tmp_path / "mau.wav", 12.0, sample_rate=44_100)
    with sample.open("rb") as handle:
        res = client.put(
            _url(job_id, "/spk_1/ref-audio"), files={"file": ("spk_1_sach.wav", handle, "audio/wav")}
        )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["ref"]["source"] == "upload" and body["ref"]["spans"] == []
    assert abs(body["ref"]["duration"] - 10.0) < 0.05
    assert body["affected_segments"] == 1
    rate, _ = wav_info(storage.ref_audio_path(job_id, "SPK_1"))
    assert rate == 24_000
    assert not list(storage.refs_dir(job_id).glob(".*"))


def test_put_ref_audio_upload_errors(
    client: TestClient, owner: Any, make_job: Callable[..., str], tmp_path: Path
) -> None:
    job_id = seed_review_job(make_job, owner)
    short = make_wav(tmp_path / "ngan.wav", 2.0)
    silent = make_wav(tmp_path / "lang.wav", 5.0, silent=True)
    cases: list[tuple[str, bytes, int, str]] = [
        ("mau.ogg", b"OggS" + b"\0" * 100, 415, "UNSUPPORTED_MEDIA_TYPE"),
        ("mau.wav", b"khong phai audio" * 10, 422, "VOICE_SAMPLE_INVALID"),
        ("ngan.wav", short.read_bytes(), 422, "VOICE_SAMPLE_INVALID"),
        ("lang.wav", silent.read_bytes(), 422, "VOICE_SAMPLE_INVALID"),
        ("to.wav", b"\0" * (10 * 1024 * 1024 + 1), 413, "FILE_TOO_LARGE"),
    ]
    for name, data, status, code in cases:
        res = client.put(
            _url(job_id, "/spk_1/ref-audio"), files={"file": (name, data, "application/octet-stream")}
        )
        assert res.status_code == status, (name, res.text)
        assert res.json()["error"]["code"] == code
    reasons = []
    for name, path in (("ngan.wav", short), ("lang.wav", silent)):
        res = client.put(
            _url(job_id, "/spk_1/ref-audio"), files={"file": (name, path.read_bytes(), "audio/wav")}
        )
        reasons.append(res.json()["error"]["details"]["reason"])
    assert reasons == ["duration", "silent"]
    other = client.put(
        _url(job_id, "/spk_1/ref-audio"), content=b"abc", headers={"Content-Type": "text/plain"}
    )
    assert other.status_code == 415
    assert not list(storage.refs_dir(job_id).glob(".*"))


def test_put_ref_audio_states(client: TestClient, owner: Any, make_job: Callable[..., str]) -> None:
    job_id = seed_review_job(make_job, owner, status="queued")
    res = client.put(_url(job_id, "/spk_0/ref-audio"), json={"segment_ids": ["seg_00001", "seg_00003"]})
    assert res.status_code == 409 and res.json()["error"]["code"] == "JOB_NOT_REVIEWABLE"
    no_stems = seed_review_job(make_job, owner, with_audio=False)
    res = client.put(_url(no_stems, "/spk_0/ref-audio"), json={"segment_ids": ["seg_00001", "seg_00003"]})
    assert res.status_code == 404 and res.json()["error"]["code"] == "OUTPUT_NOT_FOUND"


# ---- merge ----
def test_merge_speakers(
    client: TestClient, owner: Any, make_job: Callable[..., str], redis_client: Any
) -> None:
    job_id = seed_review_job(make_job, owner)
    res = client.post(_url(job_id, "/merge"), json={"source_ids": ["spk_1"], "target_id": "spk_0"})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["removed_ids"] == ["spk_1"] and body["affected_segments"] == 3
    assert body["target"]["segment_count"] == 6
    assert body["target"]["total_speech"] == 20.5
    assert body["target"]["name"] == "Lão Trương"
    assert _speaker(job_id, "SPK_1") is None
    assert not storage.ref_audio_path(job_id, "SPK_1").exists()
    with session_scope() as db:
        seg2 = db.get(Segment, (job_id, 2))
        seg1 = db.get(Segment, (job_id, 1))
        matrix = db.get(JobAddressMatrix, job_id)
        assert seg2 is not None and seg2.speaker_label == "SPK_0" and seg2.tts_stale is True
        assert seg2.vi_stale is True and seg2.version == 2
        assert seg1 is not None and seg1.addressee == "SPK_0" and seg1.vi_stale is True
        assert matrix is not None and matrix.version == 4
        assert all("SPK_1" not in (cell["from"], cell["to"]) for cell in matrix.cells)
        assert "SPK_1" not in matrix.self_terms
    removed = [e for e in stream_events(redis_client, job_id, "speaker.updated") if e["speaker"] is None]
    assert [e["speaker_id"] for e in removed] == ["spk_1"]
    assert len(stream_events(redis_client, job_id, "segment.updated")) == 5  # câu 1..4, 6 (câu 5 nói với all)
    matrix_event = stream_events(redis_client, job_id, "address_matrix.updated")[-1]
    assert matrix_event["version"] == 4 and [s["id"] for s in matrix_event["matrix"]["speakers"]] == ["spk_0"]
    matrix_get = client.get(f"/api/v1/jobs/{job_id}/address-matrix").json()
    assert [(c["from"], c["to"]) for c in matrix_get["cells"]] == [("spk_0", "all")]


def test_merge_speakers_errors(client: TestClient, owner: Any, make_job: Callable[..., str]) -> None:
    job_id = seed_review_job(make_job, owner)
    for body in ({"source_ids": [], "target_id": "spk_0"}, {"source_ids": ["spk_0"], "target_id": "spk_0"}):
        assert client.post(_url(job_id, "/merge"), json=body).status_code == 400
    res = client.post(_url(job_id, "/merge"), json={"source_ids": ["spk_3"], "target_id": "spk_0"})
    assert res.status_code == 404 and res.json()["error"]["details"] == {"speaker_ids": ["spk_3"]}
    res = client.post(_url(job_id, "/merge"), json={"source_ids": ["spk_1"], "target_id": "spk_8"})
    assert res.status_code == 404 and res.json()["error"]["code"] == "SPEAKER_NOT_FOUND"
    running = seed_review_job(make_job, owner, status="running")
    res = client.post(_url(running, "/merge"), json={"source_ids": ["spk_1"], "target_id": "spk_0"})
    assert res.status_code == 409 and res.json()["error"]["code"] == "JOB_NOT_REVIEWABLE"


# ---- confirm ----
@pytest.mark.usefixtures("gpu_online")
def test_confirm_speakers(
    client: TestClient,
    owner: Any,
    make_job: Callable[..., str],
    enqueued: list[Any],  # noqa: F811
    redis_client: Any,
) -> None:
    job_id = seed_review_job(
        make_job, owner, status="awaiting_speakers", translated=False, with_tts=False, matrix=None
    )
    voice_id = _make_voice(owner.id)
    res = client.post(
        _url(job_id, "/confirm"),
        json={"speakers": [{"id": "spk_1", "name": "Cô Lan", "voice_mode": "voice", "voice_id": voice_id}]},
    )
    assert res.status_code == 202, res.text
    body = res.json()
    assert body["job_id"] == job_id and body["status"] == "awaiting_speakers"
    assert body["task"]["action"] == "address_suggest" and body["task"]["status"] == "queued"
    assert body["task"]["queue_position"] == 1
    assert body["task"]["eta_hint"] == "Đang nạp model dịch, khoảng 30 giây"
    assert body["address_matrix"] == {"status": "suggesting", "version": 1, "approved_version": None}
    with session_scope() as db:
        matrix = db.get(JobAddressMatrix, job_id)
        sp = db.get(Speaker, (job_id, "SPK_1"))
        task = db.get(Task, body["task"]["task_id"])
        assert matrix is not None and matrix.suggest_task_id == body["task"]["task_id"]
        assert sp is not None and sp.name == "Cô Lan" and sp.voice_id == voice_id
        assert task is not None and task.action == "address_suggest" and task.segment_idx is None
    assert len(enqueued) == 1
    assert client.get(f"/api/v1/jobs/{job_id}/address-matrix").json()["cells"] == []

    again = client.post(_url(job_id, "/confirm"))
    assert again.status_code == 409
    assert again.json()["error"]["details"] == {"task_ids": [body["task"]["task_id"]]}


@pytest.mark.usefixtures("gpu_online", "enqueued")
def test_confirm_speakers_voice_missing(client: TestClient, owner: Any, make_job: Callable[..., str]) -> None:
    job_id = seed_review_job(
        make_job, owner, status="awaiting_speakers", translated=False, with_tts=False, matrix=None
    )
    storage.ref_audio_path(job_id, "SPK_0").unlink()
    res = client.post(
        _url(job_id, "/confirm"),
        json={"speakers": [{"id": "spk_1", "name": "Cô Lan", "voice_mode": "voice", "voice_id": None}]},
    )
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "SPEAKER_VOICE_MISSING"
    assert res.json()["error"]["details"] == {
        "speakers": [{"speaker_id": "spk_0", "name": "Lão Trương"}, {"speaker_id": "spk_1", "name": "Cô Lan"}]
    }
    sp = _speaker(job_id, "SPK_1")
    assert sp is not None and sp.name is None and sp.voice_mode == "clone"  # không lưu gì
    with session_scope() as db:
        assert db.get(JobAddressMatrix, job_id) is None


def test_confirm_speakers_errors(
    client: TestClient,
    owner: Any,
    make_job: Callable[..., str],
    enqueued: list[Any],  # noqa: F811
) -> None:
    job_id = seed_review_job(
        make_job, owner, status="awaiting_speakers", translated=False, with_tts=False, matrix=None
    )
    offline = client.post(_url(job_id, "/confirm"), json={"speakers": [{"id": "spk_1", "name": "Cô Lan"}]})
    assert offline.status_code == 503 and offline.json()["error"]["code"] == "GPU_UNAVAILABLE"
    sp = _speaker(job_id, "SPK_1")
    assert sp is not None and sp.name is None
    unknown = client.post(_url(job_id, "/confirm"), json={"speakers": [{"id": "spk_4"}]})
    assert unknown.status_code == 404 and unknown.json()["error"]["code"] == "SPEAKER_NOT_FOUND"
    bad_voice = client.post(
        _url(job_id, "/confirm"),
        json={"speakers": [{"id": "spk_1", "voice_mode": "voice", "voice_id": "voice_zzzzzzzz"}]},
    )
    assert bad_voice.status_code == 404 and bad_voice.json()["error"]["code"] == "VOICE_NOT_FOUND"
    dup = client.post(_url(job_id, "/confirm"), json={"speakers": [{"id": "spk_1"}, {"id": "spk_1"}]})
    assert dup.status_code == 400
    reviewed = seed_review_job(make_job, owner)
    res = client.post(_url(reviewed, "/confirm"))
    assert res.status_code == 409 and res.json()["error"]["code"] == "JOB_NOT_AWAITING_SPEAKERS"
    assert enqueued == []


@pytest.mark.usefixtures("gpu_online", "enqueued")
def test_confirm_again_keeps_matrix(client: TestClient, owner: Any, make_job: Callable[..., str]) -> None:
    job_id = seed_review_job(make_job, owner, status="awaiting_speakers", translated=False, with_tts=False)
    res = client.post(_url(job_id, "/confirm"), json={})
    assert res.status_code == 202
    assert res.json()["address_matrix"] == {"status": "suggesting", "version": 3, "approved_version": 3}
    with session_scope() as db:
        matrix = db.get(JobAddressMatrix, job_id)
        assert matrix is not None and len(matrix.cells) == 4 and matrix.status == "suggesting"


# ---- save-as-voice ----
def test_save_as_voice(client: TestClient, owner: Any, make_job: Callable[..., str]) -> None:
    job_id = seed_review_job(make_job, owner, status="running")
    res = client.post(_url(job_id, "/spk_0/save-as-voice"), json={"name": "  Lão Trương (Phim mẫu 01) "})
    assert res.status_code == 201, res.text
    body = res.json()
    voice_id = body["id"]
    assert res.headers["location"] == f"/api/v1/voices/{voice_id}"
    assert body["name"] == "Lão Trương (Phim mẫu 01)"
    assert body["is_builtin"] is False and body["gender"] == "male"
    assert body["source"] == {"type": "speaker", "job_id": job_id, "speaker_id": "spk_0"}
    assert abs(body["duration"] - 8.0) < 0.05
    assert body["ref_text"] == "你怎么现在才来？ 快进来吧。"
    assert body["consent_note"].startswith("Lưu từ phim_mau_01 ngày ")
    assert body["consent_note"].endswith(", mẫu cắt từ video của chính người dùng")
    assert storage.voice_audio_path(voice_id).is_file()
    with session_scope() as db:
        voice = db.get(Voice, voice_id)
        assert voice is not None and voice.owner_id == owner.id and voice.source_speaker_label == "SPK_0"


def test_save_as_voice_errors(client: TestClient, owner: Any, make_job: Callable[..., str]) -> None:
    job_id = seed_review_job(make_job, owner)
    make_wav(storage.ref_audio_path(job_id, "SPK_1"), 4.0, sample_rate=24_000)
    short = client.post(_url(job_id, "/spk_1/save-as-voice"), json={"name": "Ngắn"})
    assert short.status_code == 422
    assert short.json()["error"]["details"]["reason"] == "too_short"
    for body in ({"name": ""}, {"name": "x" * 61}, {}):
        assert client.post(_url(job_id, "/spk_0/save-as-voice"), json=body).status_code == 400
    assert client.post(_url(job_id, "/spk_3/save-as-voice"), json={"name": "A"}).status_code == 404
    archived = seed_review_job(make_job, owner, status="completed", archived=True)
    res = client.post(_url(archived, "/spk_0/save-as-voice"), json={"name": "A"})
    assert res.status_code == 409 and res.json()["error"]["code"] == "JOB_ARCHIVED"
    with session_scope() as db:
        assert db.query(Voice).count() == 0


# ---- assign, split (sửa người nói từng câu, docs/adr/1005) ----
def test_assign_moves_segment_and_recuts_old_sample(
    client: TestClient, owner: Any, make_job: Callable[..., str], redis_client: Any
) -> None:
    job_id = seed_review_job(make_job, owner)
    res = client.post(_url(job_id, "/spk_0/assign"), json={"segment_ids": ["seg_00004"]})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["removed_ids"] == [] and body["affected_segments"] == 1
    assert body["speaker"]["id"] == "spk_0" and body["speaker"]["segment_count"] == 4
    with session_scope() as db:
        seg4 = db.get(Segment, (job_id, 4))
        seg2 = db.get(Segment, (job_id, 2))
        matrix = db.get(JobAddressMatrix, job_id)
        sp1 = db.get(Speaker, (job_id, "SPK_1"))
        assert seg4 is not None and seg4.speaker_label == "SPK_0"
        assert seg4.addressee is None                      # từng nói với SPK_0, nay là chính mình
        assert seg4.vi_stale is True and seg4.version == 2
        assert matrix is not None and matrix.version == 4
        # mẫu auto của SPK_1 có span 12-16 (câu 4 vừa chuyển đi): cắt lại từ câu 2 (câu 6 chồng câu 5)
        assert sp1 is not None and sp1.segment_count == 2
        assert sp1.ref_spans == [{"start": 4.5, "end": 7.5}] and sp1.ref_source == "auto"
        assert abs(sp1.ref_duration - 3.0) < 0.05 and sp1.ref_text == "路上堵车了，对不起。"
        assert seg2 is not None and seg2.tts_stale is True   # SPK_1 clone: câu đã có giọng phải sinh lại
    assert wav_info(storage.ref_audio_path(job_id, "SPK_1"))[1] == pytest.approx(3.0, abs=0.05)
    updated = {e["speaker_id"]: e for e in stream_events(redis_client, job_id, "speaker.updated")}
    assert "ref" in updated["spk_1"]["fields"] and updated["spk_0"]["affected_segments"] == 1
    seg_events = stream_events(redis_client, job_id, "segment.updated")
    assert {e["segment_id"] for e in seg_events} == {"seg_00002", "seg_00004"}
    assert stream_events(redis_client, job_id, "address_matrix.updated")[-1]["version"] == 4


def test_assign_all_segments_removes_old_speaker(
    client: TestClient, owner: Any, make_job: Callable[..., str], redis_client: Any
) -> None:
    job_id = seed_review_job(make_job, owner)
    ids = ["seg_00002", "seg_00004", "seg_00006", "seg_00001"]   # câu 1 đã thuộc spk_0: bỏ qua
    res = client.post(_url(job_id, "/spk_0/assign"), json={"segment_ids": ids})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["removed_ids"] == ["spk_1"] and body["affected_segments"] == 3
    assert body["speaker"]["segment_count"] == 6
    assert _speaker(job_id, "SPK_1") is None
    assert not storage.ref_audio_path(job_id, "SPK_1").exists()
    with session_scope() as db:
        seg1 = db.get(Segment, (job_id, 1))
        matrix = db.get(JobAddressMatrix, job_id)
        assert seg1 is not None and seg1.addressee is None    # từng nói với SPK_1 (đã gộp vào chính mình)
        assert matrix is not None and all("SPK_1" not in (c["from"], c["to"]) for c in matrix.cells)
    removed = [e for e in stream_events(redis_client, job_id, "speaker.updated") if e["speaker"] is None]
    assert [e["speaker_id"] for e in removed] == ["spk_1"]


def test_split_creates_speaker_with_auto_sample(
    client: TestClient, owner: Any, make_job: Callable[..., str], redis_client: Any
) -> None:
    job_id = seed_review_job(make_job, owner)
    res = client.post(_url(job_id, "/split"), json={"segment_ids": ["seg_00004"], "name": "Bà chủ quán"})
    assert res.status_code == 201, res.text
    body = res.json()
    new = body["speaker"]
    assert new["id"] == "spk_2" and new["label"] == "SPK_2" and new["name"] == "Bà chủ quán"
    assert new["segment_count"] == 1 and new["voice_mode"] == "clone" and new["relation"] is None
    assert new["ref"]["spans"] == [{"start": 12.0, "end": 16.0}] and new["ref"]["source"] == "auto"
    assert new["ref"]["duration"] == pytest.approx(4.0, abs=0.05)
    assert body["removed_ids"] == [] and body["affected_segments"] == 1
    assert storage.ref_audio_path(job_id, "SPK_2").is_file()
    sp2 = _speaker(job_id, "SPK_2")
    assert sp2 is not None and sp2.ref_text == "今天真冷啊。"
    listed = client.get(_url(job_id)).json()["items"]
    assert [item["id"] for item in listed] == ["spk_0", "spk_1", "spk_2"]
    events = stream_events(redis_client, job_id, "speaker.updated")
    created = [e for e in events if e["speaker_id"] == "spk_2"]
    assert created and "created" in created[0]["fields"]


def test_split_without_clean_speech_has_no_sample(
    client: TestClient, owner: Any, make_job: Callable[..., str]
) -> None:
    job_id = seed_review_job(make_job, owner)
    # câu 6 (24-26 s) chồng câu 5 (20-24,5 s): không có lời sạch để làm mẫu
    res = client.post(_url(job_id, "/split"), json={"segment_ids": ["seg_00006"]})
    assert res.status_code == 201, res.text
    new = res.json()["speaker"]
    assert new["name"] == "Nhân vật 3" and new["ref"]["duration"] == 0 and new["ref"]["spans"] == []
    assert not storage.ref_audio_path(job_id, "SPK_2").exists()


def test_assign_split_errors(client: TestClient, owner: Any, make_job: Callable[..., str]) -> None:
    job_id = seed_review_job(make_job, owner)
    for body in ({"segment_ids": []}, {"segment_ids": ["seg_00001", "seg_00001"]},
                 {"segment_ids": ["seg_00001"], "speaker": "spk_0"}):
        assert client.post(_url(job_id, "/spk_0/assign"), json=body).status_code == 400
        assert client.post(_url(job_id, "/split"), json=body).status_code == 400
    blank = client.post(_url(job_id, "/split"), json={"segment_ids": ["seg_00001"], "name": " "})
    assert blank.status_code == 400
    res = client.post(_url(job_id, "/spk_0/assign"), json={"segment_ids": ["seg_00002", "seg_00099", "x"]})
    assert res.status_code == 404 and res.json()["error"]["code"] == "SEGMENT_NOT_FOUND"
    assert res.json()["error"]["details"] == {"segment_ids": ["seg_00099", "x"]}
    res = client.post(_url(job_id, "/spk_7/assign"), json={"segment_ids": ["seg_00002"]})
    assert res.status_code == 404 and res.json()["error"]["code"] == "SPEAKER_NOT_FOUND"
    with session_scope() as db:
        seg2 = db.get(Segment, (job_id, 2))
        assert seg2 is not None and seg2.speaker_label == "SPK_1"   # lỗi thì không đổi gì
    running = seed_review_job(make_job, owner, status="running")
    for url, body in ((_url(running, "/spk_0/assign"), {"segment_ids": ["seg_00002"]}),
                      (_url(running, "/split"), {"segment_ids": ["seg_00002"]})):
        res = client.post(url, json=body)
        assert res.status_code == 409 and res.json()["error"]["code"] == "JOB_NOT_REVIEWABLE"
    archived = seed_review_job(make_job, owner, archived=True)
    res = client.post(_url(archived, "/split"), json={"segment_ids": ["seg_00002"]})
    assert res.status_code == 409 and res.json()["error"]["code"] == "JOB_ARCHIVED"
