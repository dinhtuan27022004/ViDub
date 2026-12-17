"""Dữ liệu mẫu cho test router segments, speakers, address và app.core.tasks.

`seed_review_job(...)` dựng một job đã qua diarize (và tuỳ chọn đã dịch, đã có giọng, có ma trận xưng hô):

- Nhân vật SPK_0 (“Lão Trương”, clone) và SPK_1 (mặc định “Nhân vật 2”, clone), mỗi người có refs/SPK_n.wav
  8 giây.
- 6 câu (idx: start-end, người nói -> người nghe):
  1: 1.00-4.00 SPK_0->SPK_1, 2: 4.50-7.50 SPK_1->SPK_0, 3: 8.00-12.00 SPK_0->SPK_1,
  4: 12.00-16.00 SPK_1->SPK_0, 5: 20.00-24.50 SPK_0->all, 6: 24.00-26.00 SPK_1->SPK_0 (chồng câu 5).
- audio/source_16k.wav và stems/vocals.wav dài 30 giây (sóng sin, ffmpeg lavfi).
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from app.core import storage
from app.core.heartbeat import write_worker_status
from app.db.models import JobAddressMatrix, Segment, Speaker
from app.db.session import session_scope

ALL_STAGES_BEFORE = ("extract", "separate", "asr", "diarize")

SEGMENTS: tuple[tuple[int, float, float, str, str], ...] = (
    (1, 1.00, 4.00, "SPK_0", "SPK_1"),
    (2, 4.50, 7.50, "SPK_1", "SPK_0"),
    (3, 8.00, 12.00, "SPK_0", "SPK_1"),
    (4, 12.00, 16.00, "SPK_1", "SPK_0"),
    (5, 20.00, 24.50, "SPK_0", "all"),
    (6, 24.00, 26.00, "SPK_1", "SPK_0"),
)
TEXTS = {
    1: "你怎么现在才来？",
    2: "路上堵车了，对不起。",
    3: "快进来吧。",
    4: "今天真冷啊。",
    5: "大家都坐吧。",
    6: "谢谢您。",
}
# Thời gian nói thật của câu gốc (mốc từ của asr, khoảng 4,5 âm tiết/giây): ngân sách âm tiết tính trên thời
# gian này và nhịp nói của hai ngôn ngữ (ADR 0998), không phải cả khe.
SPEECH = {1: 1.6, 2: 1.8, 3: 0.6, 4: 1.1, 5: 1.1, 6: 0.7}
VI = {
    1: "Sao giờ anh mới tới?",
    2: "Đường kẹt xe quá, xin lỗi nhé.",
    3: "Vào đi.",
    4: "Hôm nay lạnh thật.",
    5: "Mọi người ngồi đi.",
    6: "Cảm ơn ông.",
}


def make_wav(path: Path, seconds: float, *, sample_rate: int = 16_000, silent: bool = False) -> Path:
    """WAV PCM 16-bit mono bằng ffmpeg lavfi: sóng sin 220 Hz hoặc im lặng."""
    path.parent.mkdir(parents=True, exist_ok=True)
    source = (
        f"anullsrc=r={sample_rate}:cl=mono" if silent else f"sine=frequency=220:sample_rate={sample_rate}"
    )
    subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            source,
            "-t",
            f"{seconds:.3f}",
            "-ac",
            "1",
            "-c:a",
            "pcm_s16le",
            str(path),
        ],
        check=True,
        capture_output=True,
        timeout=30,
    )
    return path


def wav_info(path: Path) -> tuple[int, float]:
    """(sample_rate, duration) đọc bằng ffprobe."""
    out = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "stream=sample_rate,duration",
            "-of",
            "json",
            str(path),
        ],
        check=True,
        capture_output=True,
        timeout=30,
    )
    stream = json.loads(out.stdout)["streams"][0]
    return int(stream["sample_rate"]), float(stream["duration"])


def seed_review_job(
    make_job: Callable[..., str],
    owner: Any,
    *,
    status: str = "awaiting_review",
    translated: bool = True,
    with_tts: bool = True,
    matrix: str | None = "ready",
    approved: bool = True,
    archived: bool = False,
    with_audio: bool = True,
    with_refs: bool = True,
    stages: dict[str, str] | None = None,
) -> str:
    """Job đã qua diarize (xem đầu module); translated: stage translate done và mọi câu có vi; with_tts: câu 1
    và 2 có tts/{idx}.wav; matrix: None (chưa confirm), "suggesting" hoặc "ready"."""
    stage_status = dict.fromkeys(ALL_STAGES_BEFORE, "done")
    if translated:
        stage_status["translate"] = "done"
    if stages:
        stage_status.update(stages)
    job_id = make_job(owner, status=status, stages=stage_status, archived=archived)
    if with_audio:
        make_wav(storage.audio_source_16k_path(job_id), 30.0)
        make_wav(storage.stems_vocals_path(job_id), 30.0)
    if with_refs:
        for label in ("SPK_0", "SPK_1"):
            make_wav(storage.ref_audio_path(job_id, label), 8.0, sample_rate=24_000)
    if with_tts:
        for idx in (1, 2):
            make_wav(storage.tts_audio_path(job_id, idx), 2.5, sample_rate=24_000)
    with session_scope() as db:
        db.add_all(
            [
                Speaker(
                    job_id=job_id,
                    label="SPK_0",
                    name="Lão Trương",
                    relation={"age_group": "older", "gender": "male", "role": None},
                    voice_mode="clone",
                    ref_audio="refs/SPK_0.wav",
                    ref_spans=[{"start": 1.0, "end": 4.0}, {"start": 8.0, "end": 12.0}],
                    ref_duration=7.0,
                    ref_source="auto",
                    segment_count=3,
                    total_speech=11.5,
                ),
                Speaker(
                    job_id=job_id,
                    label="SPK_1",
                    name=None,
                    relation=None,
                    voice_mode="clone",
                    ref_audio="refs/SPK_1.wav",
                    ref_spans=[{"start": 4.5, "end": 7.5}, {"start": 12.0, "end": 16.0}],
                    ref_duration=7.0,
                    ref_source="auto",
                    segment_count=3,
                    total_speech=9.0,
                ),
            ]
        )
        db.flush()
        for idx, start, end, speaker, addressee in SEGMENTS:
            seg = Segment(
                job_id=job_id,
                idx=idx,
                start_sec=start,
                end_sec=end,
                speaker_label=speaker,
                addressee=addressee if matrix == "ready" else None,
                text=TEXTS[idx],
                words=[{"w": TEXTS[idx][:2], "start": start, "end": start + SPEECH[idx], "score": 0.9}],
                asr_confidence=0.5 if idx == 4 else 0.9,
                vi=VI[idx] if translated else None,
                vi_max_chars=None,
            )
            if with_tts and idx in (1, 2):
                seg.tts_status = "done"
                seg.tts_audio = f"tts/{idx}.wav"
                seg.tts_duration = 2.4
                seg.tts_target_duration = round(end - start, 2)
                seg.tts_duration_mode = 2
                seg.tts_speed = 1.0
            db.add(seg)
        if matrix is not None:
            ready = matrix == "ready"
            db.add(
                JobAddressMatrix(
                    job_id=job_id,
                    status=matrix,
                    version=3,
                    self_terms={"SPK_0": "tôi", "SPK_1": "tôi"} if ready else {},
                    suggested_self_terms={"SPK_0": "tôi", "SPK_1": "tôi"} if ready else {},
                    cells=(
                        [
                            _cell("SPK_0", "SPK_1", "anh", 2),
                            _cell("SPK_0", "all", "mọi người", 1),
                            _cell("SPK_1", "SPK_0", "ông", 3),
                            _cell("SPK_1", "all", None, 0),
                        ]
                        if ready
                        else []
                    ),
                    approved_version=3 if (ready and approved) else None,
                )
            )
    return job_id


def _cell(src: str, dst: str, term: str | None, line_count: int) -> dict[str, Any]:
    return {
        "from": src,
        "to": dst,
        "term": term,
        "suggested_term": term,
        "edited": False,
        "line_count": line_count,
    }


def stream_events(redis_client: Any, job_id: str, event: str | None = None) -> list[dict[str, Any]]:
    """Các sự kiện đã XADD vào events:{job_id} (lọc theo loại nếu có)."""
    entries = redis_client.xrange(f"events:{job_id}")
    result = []
    for _id, fields in entries:
        if event is None or fields["event"] == event:
            result.append({"event": fields["event"], **json.loads(fields["data"])})
    return result


@pytest.fixture
def gpu_online(redis_client: Any) -> None:
    """Worker GPU có heartbeat."""
    write_worker_status("gpu", {"worker_id": "gpu@test"})


@pytest.fixture
def enqueued(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str | None, list[str]]]:
    """Thay enqueue_single_tasks bằng hàm ghi lại lời gọi (không đẩy Celery thật)."""
    calls: list[tuple[str | None, list[str]]] = []

    def fake_enqueue(job_id: str | None, task_ids: Any) -> str:
        calls.append((job_id, list(task_ids)))
        return f"celery-{len(calls)}"

    monkeypatch.setattr("app.worker.tasks.enqueue_single_tasks", fake_enqueue)
    return calls
