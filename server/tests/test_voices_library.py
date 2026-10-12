"""Thư viện giọng: POST /voices, GET /voices, PATCH, GET audio, DELETE (Hợp đồng API, Giọng đọc)."""

from __future__ import annotations

import json
import subprocess
import wave
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core import storage
from app.core.enums import JobStatus
from app.db.models import Job, Segment, Speaker, Voice
from app.db.session import SessionLocal, get_for_update, session_scope, unique_id
from app.settings import get_settings
from app.voices import service as voice_service
from tests.conftest import DEFAULT_JOB_OPTIONS, Account

VOICES = "/api/v1/voices"
CONSENT = "Anh Minh đồng ý cho nhóm dùng giọng trong đồ án, có văn bản ký ngày 30/09/2026"


# ---- Trợ giúp ----
def make_audio(path: Path, duration: float, *, silent: bool = False, fmt: str = "wav") -> Path:
    """Sinh file âm thanh thử bằng ffmpeg (sóng sin 220 Hz hoặc im lặng)."""
    source = "anullsrc=r=44100:cl=stereo" if silent else "sine=frequency=220:sample_rate=44100"
    codec = {"wav": ["-c:a", "pcm_s16le"], "mp3": ["-c:a", "libmp3lame"], "flac": ["-c:a", "flac"]}
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            source,
            "-t",
            f"{duration}",
            *codec.get(fmt, []),
            str(path),
        ],
        check=True,
    )
    return path


@pytest.fixture
def audio_dir(tmp_path: Path) -> Path:
    path = tmp_path / "audio"
    path.mkdir()
    return path


def _upload(
    client: TestClient,
    path: Path,
    *,
    filename: str | None = None,
    headers: dict[str, str] | None = None,
    **fields: Any,
) -> Any:
    data = {"name": "Giọng nam trầm (Minh)", "consent_note": CONSENT, **fields}
    data = {key: value for key, value in data.items() if value is not None}
    with path.open("rb") as handle:
        return client.post(
            VOICES,
            data=data,
            files={"file": (filename or path.name, handle, "application/octet-stream")},
            headers=headers or {},
        )


def _code(response: Any) -> str:
    return str(response.json()["error"]["code"])


def add_voice(
    owner_id: str | None,
    *,
    name: str = "Giọng thử",
    gender: str | None = "male",
    ref_text: str | None = None,
    with_file: bool = True,
) -> str:
    """Thêm dòng voices (và file wav) trực tiếp vào CSDL."""
    with session_scope() as db:
        voice_id = unique_id(db, Voice)
        db.add(
            Voice(
                id=voice_id,
                owner_id=owner_id,
                name=name,
                gender=gender,
                audio_path=storage.voice_audio_rel(voice_id),
                duration=6.0,
                ref_text=ref_text,
                source_type="upload",
                consent_note=CONSENT,
            )
        )
    if with_file:
        path = storage.voice_audio_path(voice_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(path), "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(24000)
            wav.writeframes(b"\x01\x00" * 24000)
    return voice_id


def add_speaker(job_id: str, label: str, *, voice_id: str | None = None, segments: int = 0) -> None:
    """Nhân vật (voice_mode voice khi có voice_id) cùng các câu đã có giọng."""
    with session_scope() as db:
        db.add(
            Speaker(
                job_id=job_id,
                label=label,
                name=None,
                voice_mode="voice" if voice_id else "clone",
                voice_id=voice_id,
                ref_audio=f"refs/{label}.wav",
                ref_spans=[{"start": 1.0, "end": 7.0}],
                ref_duration=6.0,
                ref_source="auto",
                segment_count=segments,
                total_speech=float(segments),
            )
        )
        db.flush()
        last = int(
            db.scalar(select(func.coalesce(func.max(Segment.idx), 0)).where(Segment.job_id == job_id)) or 0
        )
        for offset in range(segments):
            idx = last + 1 + offset
            db.add(
                Segment(
                    job_id=job_id,
                    idx=idx,
                    start_sec=float(idx),
                    end_sec=float(idx) + 0.9,
                    speaker_label=label,
                    text="Hello",
                    vi="Xin chào",
                    tts_status="done",
                    tts_audio=f"tts/{idx}.wav",
                    tts_duration=0.8,
                )
            )


# ---- POST /voices ----
def test_upload_normalizes_and_cuts_to_10_seconds(
    client: TestClient, make_user: Callable[..., Account], login_user: Callable[..., str], audio_dir: Path
) -> None:
    account = make_user()
    login_user(client, account)
    response = _upload(client, make_audio(audio_dir / "giong.wav", 12.4), gender="male")
    assert response.status_code == 201, response.text
    body = response.json()
    voice_id = body["id"]
    assert response.headers["location"] == f"/api/v1/voices/{voice_id}"
    assert body == {
        "id": voice_id,
        "is_builtin": False,
        "name": "Giọng nam trầm (Minh)",
        "gender": "male",
        "duration": 10.0,
        "ref_text": None,
        "source": {"type": "upload"},
        "consent_note": CONSENT,
        "created_at": body["created_at"],
    }
    path = storage.voice_audio_path(voice_id)
    with wave.open(str(path), "rb") as wav:
        assert wav.getnchannels() == 1
        assert wav.getframerate() == 24000
    with session_scope() as db:
        voice = db.get(Voice, voice_id)
        assert voice is not None
        assert voice.owner_id == account.id
        assert voice.audio_path == f"voices/{voice_id}.wav"
        assert voice.source_type == "upload"
    # Không để lại file tạm.
    assert not list(storage.voices_tmp_dir().glob("upload-*"))


def test_upload_with_ref_text_keeps_full_length(
    client: TestClient, make_user: Callable[..., Account], login_user: Callable[..., str], audio_dir: Path
) -> None:
    login_user(client, make_user())
    ref_text = "Hôm nay tôi đọc thử vài câu để nhóm lưu lại giọng của mình."
    response = _upload(
        client, make_audio(audio_dir / "giong.mp3", 12.4, fmt="mp3"), ref_text=f"  {ref_text} ", gender=""
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["ref_text"] == ref_text
    assert body["gender"] is None
    assert 12.0 <= body["duration"] <= 12.5


def test_upload_by_api_key_creates_builtin_voice(
    client: TestClient, api_key_headers: dict[str, str], audio_dir: Path
) -> None:
    response = _upload(client, make_audio(audio_dir / "giong.flac", 6, fmt="flac"), headers=api_key_headers)
    assert response.status_code == 201, response.text
    assert response.json()["is_builtin"] is True
    with session_scope() as db:
        voice = db.get(Voice, response.json()["id"])
        assert voice is not None
        assert voice.owner_id is None


@pytest.mark.parametrize(
    ("duration", "silent", "reason"),
    [(3.0, False, "too_short"), (16.0, False, "too_long"), (8.0, True, "silent")],
)
def test_upload_rejects_invalid_samples(
    client: TestClient,
    make_user: Callable[..., Account],
    login_user: Callable[..., str],
    audio_dir: Path,
    duration: float,
    silent: bool,
    reason: str,
) -> None:
    login_user(client, make_user())
    response = _upload(client, make_audio(audio_dir / "giong.wav", duration, silent=silent))
    assert response.status_code == 422, response.text
    assert _code(response) == "VOICE_SAMPLE_INVALID"
    assert response.json()["error"]["details"]["reason"] == reason
    with session_scope() as db:
        assert db.scalar(select(func.count()).select_from(Voice)) == 0
    assert not list(storage.voices_dir().glob("voice_*.wav"))


def test_upload_unreadable_file_is_sample_invalid(
    client: TestClient, make_user: Callable[..., Account], login_user: Callable[..., str], tmp_path: Path
) -> None:
    login_user(client, make_user())
    junk = tmp_path / "hong.wav"
    junk.write_bytes(b"day khong phai am thanh" * 100)
    response = _upload(client, junk)
    assert response.status_code == 422
    assert response.json()["error"]["details"]["reason"] == "unreadable"


def test_upload_rejects_wrong_type(
    client: TestClient, make_user: Callable[..., Account], login_user: Callable[..., str], tmp_path: Path
) -> None:
    login_user(client, make_user())
    text_file = tmp_path / "ghi_chu.txt"
    text_file.write_text("xin chào", encoding="utf-8")
    response = _upload(client, text_file)
    assert response.status_code == 415
    assert _code(response) == "UNSUPPORTED_MEDIA_TYPE"
    # Đuôi đúng nhưng nội dung là video không có tiếng: 415.
    video = tmp_path / "video.m4a"
    subprocess.run(
        [
            "ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
            "testsrc=size=64x64:rate=5", "-t", "6", "-an", "-f", "mp4", str(video),
        ],
        check=True,
    )  # fmt: skip
    response = _upload(client, video)
    assert response.status_code == 415, response.text


def test_upload_validation_order(
    client: TestClient, make_user: Callable[..., Account], login_user: Callable[..., str], audio_dir: Path
) -> None:
    login_user(client, make_user())
    sample = make_audio(audio_dir / "giong.wav", 6)
    response = _upload(client, sample, name="   ", consent_note="")
    assert response.status_code == 400
    assert response.json()["error"]["details"]["fields"][0]["field"] == "name"
    response = _upload(client, sample, gender="other")
    assert response.status_code == 400
    response = _upload(client, sample, ref_text="a" * 501)
    assert response.status_code == 400
    assert response.json()["error"]["details"]["fields"][0]["field"] == "ref_text"
    response = _upload(client, sample, consent_note="   ")
    assert response.status_code == 422
    assert _code(response) == "CONSENT_REQUIRED"
    response = _upload(client, sample, consent_note=None)
    assert _code(response) == "CONSENT_REQUIRED"
    missing_file = client.post(VOICES, data={"name": "A", "consent_note": CONSENT})
    assert missing_file.status_code == 400


def test_upload_too_large_and_disk_full(
    client: TestClient,
    make_user: Callable[..., Account],
    login_user: Callable[..., str],
    audio_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    login_user(client, make_user())
    sample = make_audio(audio_dir / "giong.wav", 6)
    monkeypatch.setattr(storage, "disk_free_bytes", lambda: 0)
    response = _upload(client, sample)
    assert response.status_code == 507
    assert _code(response) == "DISK_FULL"
    monkeypatch.setenv("VOICE_SAMPLE_MAX_MB", "1")
    get_settings.cache_clear()
    big = audio_dir / "lon.wav"
    big.write_bytes(b"\x00" * (1024 * 1024 + 10))
    response = _upload(client, big)
    assert response.status_code == 413
    assert _code(response) == "FILE_TOO_LARGE"


def test_upload_requires_login(client: TestClient, audio_dir: Path) -> None:
    response = _upload(client, make_audio(audio_dir / "giong.wav", 6))
    assert response.status_code == 401


# ---- GET /voices ----
def test_list_returns_builtin_and_own_with_filters(
    client: TestClient, make_user: Callable[..., Account], login_user: Callable[..., str]
) -> None:
    me, other = make_user(), make_user()
    builtin = add_voice(None, name="Giọng nam trầm (Minh)", gender="male", ref_text="Lời mẫu")
    mine = add_voice(me.id, name="Lão Trương", gender="male")
    mine_female = add_voice(me.id, name="cô Lan", gender="female")
    add_voice(other.id, name="Của người khác")
    login_user(client, me)

    response = client.get(VOICES)
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 3
    assert body["page"] == 1
    assert body["page_size"] == 20
    assert {item["id"] for item in body["items"]} == {builtin, mine, mine_female}
    assert {item["id"]: item["is_builtin"] for item in body["items"]}[builtin] is True

    males = client.get(VOICES, params={"gender": "male"}).json()
    assert {item["id"] for item in males["items"]} == {builtin, mine}
    found = client.get(VOICES, params={"q": "LÃO"}).json()
    assert [item["id"] for item in found["items"]] == [mine]
    by_name = client.get(VOICES, params={"sort": "name"}).json()
    assert [item["name"] for item in by_name["items"]] == ["cô Lan", "Giọng nam trầm (Minh)", "Lão Trương"]
    paged = client.get(VOICES, params={"page": 2, "page_size": 2}).json()
    assert len(paged["items"]) == 1
    assert paged["total"] == 3

    assert client.get(VOICES, params={"page_size": 201}).status_code == 400
    assert client.get(VOICES, params={"gender": "other"}).status_code == 400
    assert client.get(VOICES, params={"sort": "duration"}).status_code == 400


# ---- PATCH /voices/{voice_id} ----
def test_patch_voice(
    client: TestClient, make_user: Callable[..., Account], login_user: Callable[..., str]
) -> None:
    me, other = make_user(), make_user()
    mine = add_voice(me.id, name="Minh", gender="male")
    builtin = add_voice(None)
    others = add_voice(other.id)
    login_user(client, me)

    response = client.patch(f"{VOICES}/{mine}", json={"name": " Minh, nam trầm ", "gender": None})
    assert response.status_code == 200, response.text
    assert response.json()["name"] == "Minh, nam trầm"
    assert response.json()["gender"] is None
    response = client.patch(f"{VOICES}/{mine}", json={"gender": "female"})
    assert response.json()["name"] == "Minh, nam trầm"
    assert response.json()["gender"] == "female"

    assert client.patch(f"{VOICES}/{mine}", json={}).status_code == 400
    assert client.patch(f"{VOICES}/{mine}", json={"name": ""}).status_code == 400
    assert client.patch(f"{VOICES}/{mine}", json={"gender": "x"}).status_code == 400
    forbidden = client.patch(f"{VOICES}/{builtin}", json={"name": "Mới"})
    assert forbidden.status_code == 403
    assert _code(forbidden) == "FORBIDDEN"
    hidden = client.patch(f"{VOICES}/{others}", json={"name": "Mới"})
    assert hidden.status_code == 404
    assert _code(hidden) == "VOICE_NOT_FOUND"


# ---- GET /voices/{voice_id}/audio ----
def test_voice_audio(
    client: TestClient, make_user: Callable[..., Account], login_user: Callable[..., str]
) -> None:
    me, other = make_user(), make_user()
    mine = add_voice(me.id)
    builtin = add_voice(None)
    others = add_voice(other.id)
    no_file = add_voice(me.id, with_file=False)
    login_user(client, me)

    response = client.get(f"{VOICES}/{mine}/audio")
    assert response.status_code == 200
    assert response.headers["content-type"] == "audio/wav"
    assert response.headers["content-disposition"] == f'inline; filename="{mine}.wav"'
    assert response.headers["accept-ranges"] == "bytes"
    partial = client.get(f"{VOICES}/{mine}/audio", headers={"Range": "bytes=0-99"})
    assert partial.status_code == 206
    assert len(partial.content) == 100
    assert client.get(f"{VOICES}/{builtin}/audio").status_code == 200
    assert _code(client.get(f"{VOICES}/{others}/audio")) == "VOICE_NOT_FOUND"
    assert _code(client.get(f"{VOICES}/{no_file}/audio")) == "VOICE_NOT_FOUND"
    assert _code(client.get(f"{VOICES}/voice_khongco/audio")) == "VOICE_NOT_FOUND"


# ---- DELETE /voices/{voice_id} ----
def test_delete_unused_voice(
    client: TestClient, make_user: Callable[..., Account], login_user: Callable[..., str]
) -> None:
    me, other = make_user(), make_user()
    mine = add_voice(me.id)
    builtin = add_voice(None)
    others = add_voice(other.id)
    login_user(client, me)
    response = client.delete(f"{VOICES}/{mine}")
    assert response.status_code == 204
    assert response.content == b""
    with session_scope() as db:
        assert db.get(Voice, mine) is None
    assert not storage.voice_audio_path(mine).exists()
    assert client.delete(f"{VOICES}/{mine}").status_code == 404
    assert client.delete(f"{VOICES}/{builtin}").status_code == 403
    assert client.delete(f"{VOICES}/{others}").status_code == 404


def test_delete_assigned_voice_requires_force(
    client: TestClient,
    make_user: Callable[..., Account],
    login_user: Callable[..., str],
    make_job: Callable[..., str],
    redis_client: Any,
) -> None:
    me = make_user()
    voice_id = add_voice(me.id)
    done_job = make_job(me, status=JobStatus.COMPLETED.value)
    review_job = make_job(me, status=JobStatus.AWAITING_REVIEW.value)
    add_speaker(done_job, "SPK_0", voice_id=voice_id, segments=3)
    add_speaker(done_job, "SPK_1", segments=2)
    add_speaker(review_job, "SPK_1", voice_id=voice_id, segments=1)
    login_user(client, me)

    response = client.delete(f"{VOICES}/{voice_id}")
    assert response.status_code == 409
    assert _code(response) == "VOICE_IN_USE"
    assert response.json()["error"]["details"]["speakers"] == sorted(
        [{"job_id": done_job, "speaker_id": "spk_0"}, {"job_id": review_job, "speaker_id": "spk_1"}],
        key=lambda item: item["job_id"],
    )

    response = client.delete(f"{VOICES}/{voice_id}", params={"force": "true"})
    assert response.status_code == 204, response.text
    with session_scope() as db:
        assert db.get(Voice, voice_id) is None
        speaker = db.get(Speaker, (done_job, "SPK_0"))
        assert speaker is not None
        assert speaker.voice_mode == "clone"
        assert speaker.voice_id is None
        stale = db.scalars(
            select(Segment.tts_stale).where(Segment.job_id == done_job).order_by(Segment.idx)
        ).all()
        assert stale == [True, True, True, False, False]
        job = db.get(Job, done_job)
        assert job is not None
        assert job.outputs_stale is True
        assert job.data_version == 1
        other_job = db.get(Job, review_job)
        assert other_job is not None
        assert other_job.outputs_stale is False
    assert not storage.voice_audio_path(voice_id).exists()

    entries = redis_client.xrange(f"events:{done_job}")
    updates = [json.loads(f["data"]) for _, f in entries if f.get("event") == "speaker.updated"]
    assert len(updates) == 1
    assert updates[0]["speaker_id"] == "spk_0"
    assert updates[0]["affected_segments"] == 3
    assert updates[0]["speaker"]["voice_mode"] == "clone"
    assert updates[0]["speaker"]["voice_id"] is None
    # Câu vừa stale có segment.updated riêng để trình sửa phụ đề cập nhật version.
    segment_updates = [json.loads(f["data"]) for _, f in entries if f.get("event") == "segment.updated"]
    assert len(segment_updates) == 3
    assert all(item["fields"] == ["tts"] for item in segment_updates)
    assert all(item["segment"]["tts"]["stale"] is True for item in segment_updates)


def test_force_delete_blocked_by_running_job(
    client: TestClient,
    make_user: Callable[..., Account],
    login_user: Callable[..., str],
    make_job: Callable[..., str],
) -> None:
    me = make_user()
    voice_id = add_voice(me.id)
    running = make_job(me, status=JobStatus.RUNNING.value)
    add_speaker(running, "SPK_0", voice_id=voice_id)
    login_user(client, me)
    response = client.delete(f"{VOICES}/{voice_id}", params={"force": "true"})
    assert response.status_code == 409
    assert _code(response) == "JOB_NOT_REVIEWABLE"
    assert response.json()["error"]["details"]["job_ids"] == [running]
    with session_scope() as db:
        assert db.get(Voice, voice_id) is not None


def _default_voice_options(voice_id: str) -> dict[str, Any]:
    return {**DEFAULT_JOB_OPTIONS, "tts": {**DEFAULT_JOB_OPTIONS["tts"], "default_voice": voice_id}}


def test_delete_resets_default_voice_of_jobs(
    client: TestClient,
    make_user: Callable[..., Account],
    login_user: Callable[..., str],
    make_job: Callable[..., str],
) -> None:
    me = make_user()
    voice_id = add_voice(me.id)
    done = make_job(me, status=JobStatus.COMPLETED.value, options=_default_voice_options(voice_id))
    # Job đang chạy đã qua diarize: không chặn xoá, diarize không chạy lại trong lượt này.
    past_diarize = make_job(
        me,
        status=JobStatus.RUNNING.value,
        options=_default_voice_options(voice_id),
        stages={
            "extract": "done",
            "separate": "done",
            "asr": "done",
            "diarize": "done",
            "translate": "running",
        },
    )
    login_user(client, me)
    response = client.delete(f"{VOICES}/{voice_id}")
    assert response.status_code == 204, response.text
    with session_scope() as db:
        assert db.get(Voice, voice_id) is None
        for job_id in (done, past_diarize):
            job = db.get(Job, job_id)
            assert job is not None
            assert job.options["tts"]["default_voice"] == "clone"
            assert job.options["tts"]["adapter"] == "indextts25_vi"
            assert job.data_version == 1


def test_delete_blocked_by_job_waiting_for_diarize(
    client: TestClient,
    make_user: Callable[..., Account],
    login_user: Callable[..., str],
    make_job: Callable[..., str],
) -> None:
    me = make_user()
    voice_id = add_voice(me.id)
    queued = make_job(me, status=JobStatus.QUEUED.value, options=_default_voice_options(voice_id))
    login_user(client, me)
    for force in ("false", "true"):
        response = client.delete(f"{VOICES}/{voice_id}", params={"force": force})
        assert response.status_code == 409
        assert _code(response) == "JOB_NOT_REVIEWABLE"
        assert response.json()["error"]["details"]["job_ids"] == [queued]
    with session_scope() as db:
        assert db.get(Voice, voice_id) is not None
        job = db.get(Job, queued)
        assert job is not None
        assert job.options["tts"]["default_voice"] == voice_id


def test_delete_cleans_foreign_references_without_reporting_them(
    client: TestClient,
    make_user: Callable[..., Account],
    login_user: Callable[..., str],
    make_job: Callable[..., str],
) -> None:
    me, other = make_user(), make_user()
    voice_id = add_voice(me.id)
    # Tham chiếu sai từ job của tài khoản khác (không đi qua API kiểm quyền): không được chặn hay lộ ra.
    foreign = make_job(other, status=JobStatus.RUNNING.value, options=_default_voice_options(voice_id))
    add_speaker(foreign, "SPK_0", voice_id=voice_id, segments=1)
    login_user(client, me)
    response = client.delete(f"{VOICES}/{voice_id}")
    assert response.status_code == 204, response.text
    with session_scope() as db:
        assert db.get(Voice, voice_id) is None
        speaker = db.get(Speaker, (foreign, "SPK_0"))
        assert speaker is not None
        assert (speaker.voice_mode, speaker.voice_id) == ("clone", None)
        job = db.get(Job, foreign)
        assert job is not None
        assert job.options["tts"]["default_voice"] == "clone"


def test_lock_jobs_nowait_reports_busy_row(
    make_user: Callable[..., Account], make_job: Callable[..., str]
) -> None:
    me = make_user()
    job_id = make_job(me)
    holder = SessionLocal()
    db = SessionLocal()
    try:
        assert get_for_update(holder, Job, job_id) is not None  # giao dịch khác đang giữ dòng job
        assert voice_service.lock_jobs(db, [job_id], nowait=True) is None
        # Savepoint giữ transaction dùng tiếp được sau lỗi NOWAIT.
        assert db.get(Job, job_id) is not None
        holder.rollback()
        locked = voice_service.lock_jobs(db, [job_id, "job_khongcoo"], nowait=True)
        assert locked is not None
        assert list(locked) == [job_id]
    finally:
        db.rollback()
        db.close()
        holder.rollback()
        holder.close()


def test_list_ignores_blank_filters(
    client: TestClient, make_user: Callable[..., Account], login_user: Callable[..., str]
) -> None:
    me = make_user()
    add_voice(me.id, name="Giọng A", gender="male")
    add_voice(me.id, name="Giọng B", gender="female")
    login_user(client, me)
    response = client.get(VOICES, params={"gender": "", "sort": ""})
    assert response.status_code == 200, response.text
    assert response.json()["total"] == 2
