"""Khâu tts, tác vụ synthesize và nghe thử (dubcore.tts.stage) với adapter mock và adapter giả: khối
seg.tts, WAV mono 24 kHz, bỏ qua câu không đổi (hash, tts_stale, run_no), ghi job.json sau mỗi 10 câu, lỗi
một câu thành TTS_FAILED kèm segment_id, clone/clone_per_line/voice, task_params của synthesize, file task
nghe thử, và chạy qua python -m dubcore.run với profile dev."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pytest
import soundfile as sf

from dubcore.core import jobfile, progress
from dubcore.core.config import default_paths, with_default_options, with_default_run
from dubcore.core.interfaces import (
    AdapterBase,
    AdapterError,
    Stage,
    StageError,
    TTSCapabilities,
    TTSRequest,
    TTSResult,
)
from dubcore.core.interfaces import DurationControl as DC
from dubcore.core.registry import register, resolve_stage
from dubcore.tts import stage as tts_stage

SR_VOCALS = 44_100


def make_cfg(
    cfg: dict[str, Any],
    job_dir: Path | None,
    command: str = "tts",
    *,
    data_dir: Path,
    stage_over: dict[str, Any] | None = None,
    preset: str | None = None,
    run: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """cfg như dubcore.run dựng cho khâu tts, synthesize hoặc preview (paths trỏ vào data_dir của test)."""
    job = jobfile.load(job_dir) if job_dir is not None else {}
    st = stage_over or resolve_stage(cfg, Stage.TTS, "dev", 0, None, job.get("options"))
    paths = {
        **default_paths(cfg),
        "data_dir": str(data_dir),
        "jobs_dir": str(data_dir / "jobs"),
        "voices_dir": str(data_dir / "voices"),
    }
    out: dict[str, Any] = {
        "interface_version": "1.0",
        "command": command,
        "stage": "tts",
        "profile": "dev",
        "device": "cpu",
        "degrade": 0,
        "oom_level": 0,
        "adapter": st["adapter"],
        "preset": preset or st["adapter"],
        "run": run or with_default_run(job.get("run"), job.get("run_no")),
        "options": with_default_options(cfg, job.get("options")),
        "stages": {"tts": st},
        "stages_default": {"tts": st},
        "paths": paths,
    }
    if job_dir is not None:
        out["job_dir"] = str(job_dir)
        out["task_params"] = dict(job.get("task_params") or {})
    return out


def speech_like(seconds: float, sr: int = SR_VOCALS) -> np.ndarray:
    t = np.arange(int(seconds * sr)) / sr
    gate = (np.sin(2 * np.pi * 4.0 * t) > -0.2).astype(np.float32)
    return (0.3 * np.sin(2 * np.pi * 170 * t) * (gate + 0.003)).astype(np.float32)


TEXTS = [
    "Sao giờ anh mới tới?",
    "Đường kẹt xe quá, xin lỗi ông nhé.",
    "Anh đợi tôi lâu chưa?",
    "Hôm nay có 21 người đến.",
    "Đi thôi!",
]


def make_job(
    data_dir: Path,
    n: int = 5,
    *,
    modes: dict[str, str] | None = None,
    dur: float = 2.68,
    tone: Callable[..., Path],
    name: str = "job_7k2m9qxa",
) -> Path:
    """Job đã duyệt n câu (SPK_0, SPK_1 xen kẽ) có refs/SPK_n.wav và stems/vocals.wav (tiếng ở từng câu)."""
    jd = data_dir / "jobs" / name
    modes = modes or {"SPK_0": "clone", "SPK_1": "clone"}
    segments = []
    total = 4.0 + 4.0 * n
    vocals = np.zeros(int(total * SR_VOCALS), np.float32)
    for i in range(n):
        start = round(2.0 + 4.0 * i, 2)
        end = round(start + dur, 2)
        a = int(start * SR_VOCALS)
        chunk = speech_like(end - start)
        vocals[a : a + len(chunk)] = chunk
        segments.append(
            {
                "id": i + 1,
                "start": start,
                "end": end,
                "speaker": "SPK_0" if i % 2 == 0 else "SPK_1",
                "addressee": None,
                "text": f"原文 {i + 1}",
                "words": [],
                "vi": TEXTS[i % len(TEXTS)],
                "vi_edited": False,
                "vi_max_chars": 46,
                "tts_stale": False,
                "tts": None,
            }
        )
    sf.write(str(_mk(jd / "stems" / "vocals.wav")), vocals, SR_VOCALS, subtype="PCM_16")
    speakers: dict[str, Any] = {}
    for k, label in enumerate(("SPK_0", "SPK_1")):
        tone(jd / "refs" / f"{label}.wav", 6.0, freq=150 + 60 * k)
        speakers[label] = {
            "name": f"Nhân vật {k + 1}",
            "voice_mode": modes.get(label, "clone"),
            "voice_id": None,
            "ref_audio": f"refs/{label}.wav",
            "ref_text": "参考文本",
            "ref_lang": "zh",
        }
    job = {
        "job_id": "job_7k2m9qxa",
        "video": "input/source.mp4",
        "status": "running",
        "source_lang": "zh",
        "duration": total,
        "vocals": "stems/vocals.wav",
        "background": "stems/bgm.wav",
        "options": {"tts": {"adapter": "indextts25_vi", "duration_mode": 2}},
        "run_no": 1,
        "run": {"run_no": 1, "from_stage": None, "only_stale": False, "keep_manual_edits": True},
        "speakers": speakers,
        "segments": segments,
    }
    jobfile.save(jd, job)
    return jd


def _mk(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def tts_of(jd: Path) -> dict[int, dict[str, Any]]:
    return {s["id"]: s for s in jobfile.load(jd)["segments"]}


@pytest.fixture
def data_dir(fast_tmp_path: Path) -> Path:
    return fast_tmp_path / "data"


def run_stage(cfg: dict[str, Any], jd: Path, **kw: Any) -> progress.MemoryChannel:
    """Chạy khâu với MemoryChannel làm kênh của tiến trình (emit_metrics ghi vào đó như dubcore.run)."""
    ch = progress.MemoryChannel("tts")
    progress.set_current(ch)
    try:
        tts_stage.run(jd, make_cfg(cfg, jd, data_dir=jd.parents[1], **kw), ch)
    finally:
        progress.set_current(None)
    return ch


# ---- khâu tts ----


def test_run_generates_every_line(data_dir: Path, pipeline_cfg: dict[str, Any], tone: Any) -> None:
    jd = make_job(data_dir, 5, tone=tone)
    ch = run_stage(pipeline_cfg, jd)
    job = jobfile.load(jd, validate=True)
    for s in job["segments"]:
        t = s["tts"]
        assert t["audio"] == f"tts/{s['id']}.wav" and t["adapter"] == "mock" and s["tts_stale"] is False
        info = sf.info(str(jd / t["audio"]))
        assert info.samplerate == 24_000 and info.channels == 1 and info.subtype == "PCM_16"
        assert t["target_duration"] == 2.68 and t["duration_mode"] == 2 and t["strategy"] == "native"
        assert t["control"] == "total_duration" and t["seed"] == 1234 and t["run_no"] == 1
        assert len(t["hash"]) == 16 and t["attempts"] == 1
        assert t["pre_speed"] == t["total_speedup"] <= 1.3 and 1.0 <= t["speed"] <= 1.3
        assert t["pre_speed"] * t["speed"] <= 1.3 + 1e-9
        assert t["duration"] > 0 and t["overflow_sec"] >= 0 and isinstance(t["too_long"], bool)
        assert s["flags"]["too_long"] == t["too_long"]
    messages = [e["message"] for e in ch.of("progress")]
    assert messages[0] == "Đã sinh 0/5 câu" and messages[-1] == "Đã sinh 5/5 câu"
    metrics = ch.of("metrics")[0]
    assert metrics["adapter"] == "mock" and metrics["load_s"] >= 0


def test_rerun_skips_unchanged_lines(data_dir: Path, pipeline_cfg: dict[str, Any], tone: Any) -> None:
    jd = make_job(data_dir, 4, tone=tone)
    run_stage(pipeline_cfg, jd)
    stamps = {i: (jd / f"tts/{i}.wav").stat().st_mtime_ns for i in range(1, 5)}
    ch = run_stage(pipeline_cfg, jd)  # chạy lại cùng lượt (sau OOM, WORKER_LOST)
    assert [e["message"] for e in ch.of("progress")] == ["Không có câu nào cần sinh lại"]
    assert {i: (jd / f"tts/{i}.wav").stat().st_mtime_ns for i in range(1, 5)} == stamps
    with jobfile.edit(jd) as job:  # rerun từ tts, only_stale: câu 2 stale,
        job["segments"][1]["tts_stale"] = True  # câu 3 sửa vi, câu 4 mất file
        job["segments"][2]["vi"] = "Anh đợi tôi lâu lắm chưa?"
        job["run"] = {"run_no": 2, "from_stage": "tts", "only_stale": True, "keep_manual_edits": True}
        job["run_no"] = 2
    (jd / "tts/4.wav").unlink()
    ch = run_stage(pipeline_cfg, jd)
    assert [e["message"] for e in ch.of("progress")][-1] == "Đã sinh 3/3 câu"
    segs = tts_of(jd)
    assert segs[1]["tts"]["run_no"] == 1 and {segs[i]["tts"]["run_no"] for i in (2, 3, 4)} == {2}
    with jobfile.edit(jd) as job:  # only_stale=false, lượt mới: sinh lại hết
        job["run"] = {"run_no": 3, "from_stage": "tts", "only_stale": False, "keep_manual_edits": True}
    ch = run_stage(pipeline_cfg, jd)
    assert [e["message"] for e in ch.of("progress")][-1] == "Đã sinh 4/4 câu"


def test_adapter_or_mode_change_regenerates_all(
    data_dir: Path, pipeline_cfg: dict[str, Any], tone: Any
) -> None:
    jd = make_job(data_dir, 3, tone=tone)
    run_stage(pipeline_cfg, jd)
    with jobfile.edit(jd) as job:
        job["run"] = {"run_no": 2, "from_stage": "tts", "only_stale": True, "keep_manual_edits": True}
    old = {i: s["tts"]["hash"] for i, s in tts_of(jd).items()}
    ch = run_stage(pipeline_cfg, jd, preset="mock_v2")  # đổi options.tts.adapter (preset)
    assert [e["message"] for e in ch.of("progress")][-1] == "Đã sinh 3/3 câu"
    new = tts_of(jd)
    assert all(new[i]["tts"]["hash"] != old[i] and new[i]["tts"]["adapter"] == "mock_v2" for i in old)
    with jobfile.edit(jd) as job:
        job["options"]["tts"]["duration_mode"] = 1
    ch = run_stage(pipeline_cfg, jd, preset="mock_v2")
    assert [e["message"] for e in ch.of("progress")][-1] == "Đã sinh 3/3 câu"
    assert {s["tts"]["strategy"] for s in tts_of(jd).values()} == {"regenerate"}


def test_saves_every_ten_lines_and_failure_keeps_done_lines(
    data_dir: Path, pipeline_cfg: dict[str, Any], tone: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    jd = make_job(data_dir, 23, tone=tone, modes={"SPK_0": "clone", "SPK_1": "clone"})
    with jobfile.edit(jd) as job:
        for s in job["segments"]:
            s["speaker"] = "SPK_0"
        job["segments"][12]["vi"] = "..."  # câu 13 không có chữ để đọc
    sizes: list[int] = []
    real = jobfile.update_segments

    def spy(job_dir: Any, patches: Any, **kw: Any) -> Any:
        sizes.append(len(patches))
        return real(job_dir, patches, **kw)

    monkeypatch.setattr(jobfile, "update_segments", spy)
    with pytest.raises(StageError) as ei:
        run_stage(pipeline_cfg, jd)
    assert ei.value.code == "TTS_FAILED" and ei.value.details["segment_id"] == "seg_00013"
    assert ei.value.details["adapter_code"] == "EMPTY_TEXT"
    assert sizes == [10, 2]  # 10 câu, rồi phần còn lại trước khi báo lỗi
    done = [i for i, s in tts_of(jd).items() if s.get("tts")]
    assert done == list(range(1, 13))
    with jobfile.edit(jd) as job:
        job["segments"][12]["vi"] = "Được rồi."
    sizes.clear()
    ch = run_stage(pipeline_cfg, jd)
    assert [e["message"] for e in ch.of("progress")][-1] == "Đã sinh 11/11 câu" and sizes == [10, 1]


def test_adapter_error_keeps_code_and_gets_segment_id(
    data_dir: Path, pipeline_cfg: dict[str, Any], tone: Any, registry_sandbox: Any
) -> None:
    @register(Stage.TTS, "boom", venv="core")
    class Boom(AdapterBase):
        def __init__(self) -> None:
            self.capabilities = TTSCapabilities(
                languages=frozenset({"vi"}),
                sample_rate=24_000,
                clone=True,
                needs_ref_text=True,
                duration_controls=frozenset({DC.NONE}),
            )

        def load(self) -> None: ...

        def synthesize(self, req: TTSRequest) -> TTSResult:
            raise AdapterError("REF_TEXT_REQUIRED", "thiếu lời mẫu")

    jd = make_job(data_dir, 2, tone=tone)
    with pytest.raises(AdapterError) as ei:
        run_stage(pipeline_cfg, jd, stage_over={"adapter": "boom", "params": {}})
    assert ei.value.code == "REF_TEXT_REQUIRED" and ei.value.details["segment_id"] == "seg_00001"
    from dubcore.core.interfaces import stage_error

    error, code = stage_error("tts", ei.value)
    assert (error["code"], code, error["details"]["adapter_code"]) == ("TTS_FAILED", 15, "REF_TEXT_REQUIRED")


def test_clone_per_line_and_voice_modes(data_dir: Path, pipeline_cfg: dict[str, Any], tone: Any) -> None:
    jd = make_job(data_dir, 4, tone=tone, modes={"SPK_0": "clone_per_line", "SPK_1": "voice"})
    tone(data_dir / "voices" / "voice_3h8d1x7k.wav", 5.0, freq=260)
    with jobfile.edit(jd) as job:
        job["speakers"]["SPK_1"].update(voice_id="voice_3h8d1x7k", voice_ref_text="Xin chào các bạn.")
        job["segments"][2]["end"] = job["segments"][2]["start"] + 1.5  # câu ngắn: lùi về mẫu nhân vật
    run_stage(pipeline_cfg, jd)
    segs = tts_of(jd)
    assert segs[1]["tts"]["ref"] == {"source": "line", "audio": "refs/lines/1.wav"}
    assert (jd / "refs/lines/1.wav").is_file()
    assert segs[3]["tts"]["ref"] == {"source": "speaker", "fallback": "too_short"}
    assert "ref" not in segs[2]["tts"] and "ref" not in segs[4]["tts"]
    jobfile.load(jd, validate=True)
    # Đổi file giọng thư viện: hash đổi nên câu của SPK_1 được sinh lại khi only_stale.
    with jobfile.edit(jd) as job:
        job["run"] = {"run_no": 2, "from_stage": "tts", "only_stale": True, "keep_manual_edits": True}
    tone(data_dir / "voices" / "voice_3h8d1x7k.wav", 5.0, freq=330)
    ch = run_stage(pipeline_cfg, jd)
    assert [e["message"] for e in ch.of("progress")][-1] == "Đã sinh 2/2 câu"


def test_refs_are_conditioned_before_synthesis(
    data_dir: Path, pipeline_cfg: dict[str, Any], tone: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """docs/adr/0996: mẫu nhân vật thưa lời được thay bằng câu liền mạch của chính nhân vật
    (refs/SPK_0.cond.wav, refs/SPK_0.wav giữ nguyên cho trang Nhân vật), mẫu theo câu chỉ rút lặng, câu dùng
    mẫu theo câu có mẫu dự phòng (mẫu nhân vật đã làm sạch) để sinh lại khi chạm trần; seg.tts.meta ghi file
    mẫu; tắt điều kiện hoá thì hash đổi và dùng lại mẫu gốc."""
    jd = make_job(data_dir, 6, tone=tone, modes={"SPK_0": "clone", "SPK_1": "clone_per_line"})
    sr = 24_000
    parts: list[np.ndarray] = []
    for _ in range(4):  # mẫu thì thầm ngắt quãng: 4 cụm 0,4 s cách nhau 1,2 s lặng
        parts += [speech_like(0.4, sr), np.zeros(int(1.2 * sr), np.float32)]
    sf.write(str(jd / "refs" / "SPK_0.wav"), np.concatenate(parts), sr, subtype="PCM_16")
    before = (jd / "refs" / "SPK_0.wav").read_bytes()
    seen: list[TTSRequest] = []
    real = tts_stage.DurationController.synthesize

    def spy(self: Any, req: TTSRequest, *args: Any, **kwargs: Any) -> TTSResult:
        seen.append(req)
        return real(self, req, *args, **kwargs)

    monkeypatch.setattr(tts_stage.DurationController, "synthesize", spy)
    run_stage(pipeline_cfg, jd)
    segs = tts_of(jd)
    assert (jd / "refs" / "SPK_0.wav").read_bytes() == before
    assert (jd / "refs" / "SPK_0.cond.wav").is_file() and (jd / "refs" / "SPK_0.cond.json").is_file()
    meta = segs[1]["tts"]["meta"]
    assert meta["ref_file"] == "refs/SPK_0.cond.wav" and meta["ref_activity"] < 0.5
    assert meta["ref_augmented"] >= 2 and meta["ref_source_kept"] is False and meta["ref_speech_s"] >= 3.0
    by_out = {r.out_path.name: r for r in seen}
    assert by_out["1.wav"].ref is not None and by_out["1.wav"].ref.wav_path == jd / "refs" / "SPK_0.cond.wav"
    line = by_out["2.wav"]
    assert line.ref is not None and line.ref.wav_path == jd / "refs" / "lines" / "2.cond.wav"
    assert line.extra["retry_ref"].wav_path == jd / "refs" / "SPK_1.cond.wav"
    assert segs[2]["tts"]["meta"]["ref_file"] == "refs/lines/2.cond.wav"
    assert segs[2]["tts"]["ref"] == {"source": "line", "audio": "refs/lines/2.wav"}
    jobfile.load(jd, validate=True)
    old = {i: s["tts"]["hash"] for i, s in segs.items()}
    with jobfile.edit(jd) as job:
        job["run"] = {"run_no": 2, "from_stage": "tts", "only_stale": True, "keep_manual_edits": True}
    ch = run_stage(pipeline_cfg, jd)  # cùng mẫu, cùng tham số: dùng cache, không sinh lại câu nào
    assert [e["message"] for e in ch.of("progress")] == ["Không có câu nào cần sinh lại"]
    st = resolve_stage(pipeline_cfg, Stage.TTS, "dev", 0, None, jobfile.load(jd).get("options"))
    st = {**st, "ref_conditioning": {"enabled": False}}
    ch = run_stage(pipeline_cfg, jd, stage_over=st)
    assert [e["message"] for e in ch.of("progress")][-1] == "Đã sinh 6/6 câu"
    segs = tts_of(jd)
    assert all(segs[i]["tts"]["hash"] != old[i] for i in old)
    assert segs[1]["tts"]["meta"]["ref_file"] == "refs/SPK_0.wav"


def test_voice_without_id_fails_with_segment(data_dir: Path, pipeline_cfg: dict[str, Any], tone: Any) -> None:
    jd = make_job(data_dir, 2, tone=tone, modes={"SPK_0": "clone", "SPK_1": "voice"})
    with pytest.raises(StageError) as ei:
        run_stage(pipeline_cfg, jd)
    assert ei.value.code == "TTS_FAILED" and ei.value.details == {
        "adapter_code": "VOICE_MISSING",
        "speaker": "SPK_1",
        "segment_id": "seg_00002",
    }


def fake_tts(
    record: dict[str, Any], *, clone: bool = True, clone_per_line: bool = False, sample_rate: int = 16_000,
    emotion_ref: bool = False,
) -> type:
    @register(Stage.TTS, "fake", venv="core")
    class Fake(AdapterBase):
        def __init__(self) -> None:
            self.capabilities = TTSCapabilities(
                languages=frozenset({"vi"}),
                sample_rate=sample_rate,
                clone=clone,
                clone_per_line=clone_per_line,
                duration_controls=frozenset({DC.NONE, DC.TOTAL_DURATION}),
                license="test",
                emotion_ref=emotion_ref,
            )

        def load(self) -> None:
            record["loads"] = record.get("loads", 0) + 1

        def synthesize(self, req: TTSRequest) -> TTSResult:
            record.setdefault("refs", []).append(req.ref)
            record.setdefault("texts", []).append(req.text)
            record.setdefault("extras", {})[req.out_path.name] = dict(req.extra)
            record.setdefault("ref_by", {})[req.out_path.name] = req.ref
            t = np.arange(int(1.2 * sample_rate)) / sample_rate
            wav = np.concatenate(
                [np.zeros(sample_rate // 10), 0.3 * np.sin(2 * np.pi * 200 * t), np.zeros(sample_rate // 10)]
            ).astype(np.float32)
            sf.write(str(_mk(req.out_path)), wav, sample_rate, subtype="PCM_16")
            return TTSResult(
                wav_path=req.out_path, duration=1.2, sample_rate=sample_rate, control=req.control
            )

    return Fake


def test_non_clone_adapter_ignores_voices_and_output_resampled(
    data_dir: Path, pipeline_cfg: dict[str, Any], tone: Any, registry_sandbox: Any
) -> None:
    rec: dict[str, Any] = {}
    fake_tts(rec, clone=False)
    jd = make_job(data_dir, 2, tone=tone, modes={"SPK_0": "voice", "SPK_1": "clone"})  # voice_id null: bỏ qua
    with jobfile.edit(jd) as job:
        job["segments"][0]["vi"] = "Có 21 người."
    run_stage(pipeline_cfg, jd, stage_over={"adapter": "fake", "params": {}})
    assert rec["refs"] == [None, None] and rec["texts"][0] == "Có hai mươi mốt người."  # đã chuẩn hoá
    assert sf.info(str(jd / "tts/1.wav")).samplerate == 24_000


def test_clone_per_line_rejected_before_loading(
    data_dir: Path, pipeline_cfg: dict[str, Any], tone: Any, registry_sandbox: Any
) -> None:
    rec: dict[str, Any] = {}
    fake_tts(rec, clone=True, clone_per_line=False)
    jd = make_job(data_dir, 2, tone=tone, modes={"SPK_0": "clone", "SPK_1": "clone_per_line"})
    with pytest.raises(AdapterError) as ei:
        run_stage(pipeline_cfg, jd, stage_over={"adapter": "fake", "params": {}})
    assert ei.value.code == "INVALID_ADAPTER_PARAMS" and ei.value.details["speakers"] == ["SPK_1"]
    assert rec.get("loads") is None


def test_emotion_ref_follows_original_line(
    data_dir: Path, pipeline_cfg: dict[str, Any], tone: Any, registry_sandbox: Any
) -> None:
    """docs/adr/1020: adapter có emotion_ref nhận đoạn vocals gốc của chính câu (refs/emo/{idx}.wav) qua
    extra, mẫu giọng vẫn là mẫu nhân vật; seg.tts.emotion ghi mẫu và alpha; câu 0,3 s được nới cửa sổ cắt
    (docs/adr/1022); câu chồng lời lùi về cảm xúc của mẫu giọng (không có khoá trong extra, hash như khi tắt);
    đổi alpha thì sinh lại câu có mẫu; tắt thì bỏ."""
    rec: dict[str, Any] = {}
    fake_tts(rec, emotion_ref=True)
    jd = make_job(data_dir, 3, tone=tone)
    with jobfile.edit(jd) as job:
        job["segments"][1]["end"] = job["segments"][1]["start"] + 0.3   # "Ừ." 0,3 giây: nới cửa sổ
        job["segments"][2]["flags"] = {"overlap": True}                 # chồng lời: không có mẫu
    st = {"adapter": "fake", "params": {}, "emotion": {"enabled": True, "alpha": 0.6}}
    run_stage(pipeline_cfg, jd, stage_over=st)
    segs = tts_of(jd)
    ex = rec["extras"]
    assert ex["1.wav"]["emotion_ref"] == str(jd / "refs" / "emo" / "1.wav")
    assert ex["1.wav"]["emotion_alpha"] == 0.6
    assert (jd / "refs" / "emo" / "1.wav").is_file() and (jd / "refs" / "emo" / "1.json").is_file()
    assert sf.info(str(jd / "refs" / "emo" / "1.wav")).samplerate == 24_000
    assert rec["refs"][0].wav_path.name == "SPK_0.cond.wav"                  # âm sắc vẫn theo mẫu nhân vật
    assert segs[1]["tts"]["emotion"] == {"audio": "refs/emo/1.wav", "alpha": 0.6}
    assert "emotion_ref" not in ex["3.wav"] and segs[3]["tts"]["emotion"] == {"fallback": "overlap"}
    assert segs[2]["tts"]["emotion"] == {"audio": "refs/emo/2.wav", "alpha": 0.6, "extended": True}
    assert sf.info(str(jd / "refs" / "emo" / "2.wav")).duration == pytest.approx(0.8, abs=0.01)
    assert not (jd / "refs" / "emo" / "intensity.json").exists()     # adaptive, intense_ref tắt: không đo
    jobfile.load(jd, validate=True)
    hashes = {i: s["tts"]["hash"] for i, s in segs.items()}

    with jobfile.edit(jd) as job:
        job["run"] = {"run_no": 2, "from_stage": "tts", "only_stale": True, "keep_manual_edits": True}
    rec.clear()
    run_stage(pipeline_cfg, jd, stage_over={**st, "emotion": {"enabled": True, "alpha": 0.9}})
    assert sorted(rec["extras"]) == ["1.wav", "2.wav"]                       # câu 3 không có mẫu: giữ nguyên
    assert tts_of(jd)[3]["tts"]["hash"] == hashes[3]

    rec.clear()
    run_stage(pipeline_cfg, jd, stage_over={"adapter": "fake", "params": {}})   # mặc định: tắt
    assert sorted(rec["extras"]) == ["1.wav", "2.wav"]                       # hash đổi: sinh lại không mẫu
    assert all("emotion_ref" not in e for e in rec["extras"].values())
    segs = tts_of(jd)
    assert "emotion" not in segs[1]["tts"] and "emotion" not in segs[2]["tts"]


def _shout(seconds: float) -> np.ndarray:
    """Câu quát giả: to gấp đôi, cao hơn, nhiều hoạ âm (phổ sáng)."""
    t = np.arange(int(seconds * SR_VOCALS)) / SR_VOCALS
    gate = (np.sin(2 * np.pi * 4.0 * t) > -0.2).astype(np.float32)
    sig = sum((1.0 / k ** 0.8) * np.sin(2 * np.pi * 260 * k * t) for k in range(1, 20))
    return (0.6 * sig / np.max(np.abs(sig)) * (gate + 0.003)).astype(np.float32)


def test_intense_ref_and_adaptive_alpha(
    data_dir: Path, pipeline_cfg: dict[str, Any], tone: Any, registry_sandbox: Any
) -> None:
    """docs/adr/1022: câu quát của SPK_0 (câu 1, 3) dùng mẫu giọng mạnh refs/SPK_0.intense.cond.wav ghép từ
    chính các câu quát, mẫu thường thành mẫu dự phòng; câu nhỏ giọng (câu 7) lệch xa mẫu thường nên alpha cao
    hơn câu thường; seg.tts ghi độ mạnh, intense_ref, meta.ref_intense."""
    rec: dict[str, Any] = {}
    fake_tts(rec, emotion_ref=True)
    jd = make_job(data_dir, 10, tone=tone)
    vocals, sr = sf.read(str(jd / "stems" / "vocals.wav"), dtype="float32")
    segs0 = {s["id"]: s for s in jobfile.load(jd)["segments"]}
    for idx in (1, 3):
        a, b = int(segs0[idx]["start"] * sr), int(segs0[idx]["end"] * sr)
        vocals[a:b] = _shout((b - a) / sr)[: b - a]
    a, b = int(segs0[7]["start"] * sr), int(segs0[7]["end"] * sr)
    vocals[a:b] *= 0.3
    sf.write(str(jd / "stems" / "vocals.wav"), vocals, sr, subtype="PCM_16")
    st = {"adapter": "fake", "params": {}, "emotion": {"enabled": True, "adaptive": True, "intense_ref": True,
                                                     "intense_min_speech_s": 2.0}}
    run_stage(pipeline_cfg, jd, stage_over=st)
    segs, ex, ref_by = tts_of(jd), rec["extras"], rec["ref_by"]
    assert (jd / "refs" / "SPK_0.intense.cond.wav").is_file()
    assert (jd / "refs" / "emo" / "intensity.json").is_file()
    for idx in (1, 3):
        name = f"{idx}.wav"
        assert ref_by[name].wav_path == jd / "refs" / "SPK_0.intense.cond.wav"
        assert ex[name]["retry_ref"].wav_path == jd / "refs" / "SPK_0.cond.wav"      # dự phòng: mẫu thường
        emo = segs[idx]["tts"]["emotion"]
        assert emo["intense_ref"] is True and emo["intensity"] > 1.0 and emo["alpha"] == pytest.approx(0.6)
        assert segs[idx]["tts"]["meta"]["ref_intense"] is True
        assert segs[idx]["tts"]["meta"]["ref_file"] == "refs/SPK_0.intense.cond.wav"
    assert ref_by["5.wav"].wav_path == jd / "refs" / "SPK_0.cond.wav" and "retry_ref" not in ex["5.wav"]
    assert "intense_ref" not in segs[5]["tts"]["emotion"]
    assert segs[7]["tts"]["emotion"]["intensity"] < -0.5
    assert segs[7]["tts"]["emotion"]["alpha"] > segs[5]["tts"]["emotion"]["alpha"]
    assert ref_by["2.wav"].wav_path == jd / "refs" / "SPK_1.cond.wav"              # SPK_1 không có câu quát
    jobfile.load(jd, validate=True)


def test_emotion_ignored_by_adapter_without_capability(
    data_dir: Path, pipeline_cfg: dict[str, Any], tone: Any, registry_sandbox: Any
) -> None:
    rec: dict[str, Any] = {}
    fake_tts(rec)
    jd = make_job(data_dir, 2, tone=tone)
    run_stage(pipeline_cfg, jd, stage_over={"adapter": "fake", "params": {}, "emotion": {"enabled": True}})
    assert all("emotion_ref" not in e for e in rec["extras"].values()) and not (jd / "refs" / "emo").exists()
    assert all("emotion" not in s["tts"] for s in tts_of(jd).values())


# ---- synthesize ----


def test_synthesize_task(data_dir: Path, pipeline_cfg: dict[str, Any], tone: Any) -> None:
    jd = make_job(data_dir, 4, tone=tone, modes={"SPK_0": "clone", "SPK_1": "voice"})
    with jobfile.edit(jd) as job:
        job["task_params"] = {
            "seg_00001": {
                "task_id": "task_k2p9x4mz",
                "seed": 42,
                "duration_mode": 2,
                "target_duration": 2.68,
            },
            "seg_00003": {
                "task_id": "task_m7c3v8wq",
                "seed": 7,
                "duration_mode": 1,
                "target_duration": 2.68,
                "duration_factor": 1.25,
            },
            "seg_00002": {"task_id": "task_6v2n8k4p", "seed": 1, "duration_mode": 2, "target_duration": 2.68},
        }
    ch = progress.MemoryChannel("tts")
    out = tts_stage.run_task(
        "synthesize",
        jd,
        make_cfg(pipeline_cfg, jd, "synthesize", data_dir=data_dir),
        ["seg_00001", "seg_00003", "seg_00002"],
        ch,
    )
    assert out.done == ["seg_00001", "seg_00003"] and out.failed == ["seg_00002"]
    segs = tts_of(jd)
    assert segs[1]["tts"]["seed"] == 42 and segs[1]["tts_stale"] is False and segs[4]["tts"] is None
    t3 = segs[3]["tts"]
    assert t3["duration_factor"] == 1.25 and t3["control"] == "speed" and t3["strategy"] == "regenerate"
    assert t3["duration_mode"] == 1 and t3["seed"] == 7
    done = {e["segment_id"]: e for e in ch.of("segment_done")}
    assert done["seg_00001"]["task_id"] == "task_k2p9x4mz" and done["seg_00001"]["audio"] == "tts/1.wav"
    assert done["seg_00001"]["duration"] == segs[1]["tts"]["duration"]
    failed = ch.of("segment_failed")[0]
    assert failed["task_id"] == "task_6v2n8k4p" and failed["error"]["code"] == "TTS_FAILED"
    assert failed["error"]["details"]["adapter_code"] == "VOICE_MISSING"
    jobfile.load(jd, validate=True)


def test_synthesized_seed_survives_stage_rerun(
    data_dir: Path, pipeline_cfg: dict[str, Any], tone: Any
) -> None:
    jd = make_job(data_dir, 3, tone=tone)
    with jobfile.edit(jd) as job:
        job["task_params"] = {
            "seg_00002": {"task_id": "task_k2p9x4mz", "seed": 42, "duration_mode": 2, "target_duration": 2.68}
        }
    tts_stage.run_task(
        "synthesize",
        jd,
        make_cfg(pipeline_cfg, jd, "synthesize", data_dir=data_dir),
        ["seg_00002"],
        progress.MemoryChannel(),
    )
    take = (jd / "tts/2.wav").read_bytes()
    ch = run_stage(pipeline_cfg, jd)  # lượt 1 sau khi duyệt: chỉ sinh câu 1 và 3
    assert [e["message"] for e in ch.of("progress")][-1] == "Đã sinh 2/2 câu"
    assert (jd / "tts/2.wav").read_bytes() == take and tts_of(jd)[2]["tts"]["seed"] == 42
    with jobfile.edit(jd) as job:
        job["run"] = {"run_no": 2, "from_stage": "tts", "only_stale": True, "keep_manual_edits": True}
    ch = run_stage(pipeline_cfg, jd)  # "Tạo lại video": không câu nào đổi
    assert [e["message"] for e in ch.of("progress")] == ["Không có câu nào cần sinh lại"]


# ---- nghe thử ----


def test_preview(data_dir: Path, pipeline_cfg: dict[str, Any], tone: Any, tmp_path: Path) -> None:
    ref = tone(data_dir / "voices" / "voice_3h8d1x7k.wav", 5.0)
    task_file = data_dir / "voices" / "tmp" / "task_9w3c5h7e.json"
    items = [
        {
            "task_id": "task_9w3c5h7e",
            "text": "Sao giờ anh mới tới?",
            "ref_audio": str(ref),
            "ref_text": None,
            "seed": 42,
            "out": str(data_dir / "voices" / "tmp" / "task_9w3c5h7e.wav"),
        },
        {
            "task_id": "task_2b7q4c9k",
            "text": "Ngoài thư mục",
            "ref_audio": str(ref),
            "ref_text": None,
            "seed": 1,
            "out": str(tmp_path / "outside.wav"),
        },
        {
            "task_id": "task_3r6t9w2y",
            "text": "Không có mẫu",
            "ref_audio": str(data_dir / "voices" / "none.wav"),
            "out": str(data_dir / "voices" / "tmp" / "task_3r6t9w2y.wav"),
        },
    ]
    _mk(task_file).write_text(json.dumps({"adapter": "mock", "items": items}), encoding="utf-8")
    ch = progress.MemoryChannel("tts")
    out = tts_stage.run_preview(task_file, make_cfg(pipeline_cfg, None, "preview", data_dir=data_dir), ch)
    assert out.done == ["task_9w3c5h7e"] and out.failed == ["task_2b7q4c9k", "task_3r6t9w2y"]
    done = ch.of("task_done")[0]
    wav = data_dir / "voices" / "tmp" / "task_9w3c5h7e.wav"
    assert done["task_id"] == "task_9w3c5h7e" and done["out"] == str(wav) and done["adapter"] == "mock"
    assert done["duration"] == pytest.approx(5 * 0.22, rel=0.1)
    assert sf.info(str(wav)).samplerate == 24_000 and not (tmp_path / "outside.wav").exists()
    codes = [e["error"]["details"]["adapter_code"] for e in ch.of("task_failed")]
    assert codes == ["INVALID_PATH", "REF_AUDIO_MISSING"]


def test_planned_speed_and_slot() -> None:
    assert tts_stage.planned_speed(2.61, 2.68, 1.0, 1.3, 1.3) == 1.0
    assert tts_stage.planned_speed(3.0, 2.68, 1.0, 1.3, 1.3) == pytest.approx(1.1194, abs=1e-4)
    assert tts_stage.planned_speed(5.0, 2.68, 1.2, 1.3, 1.3) == pytest.approx(1.0833, abs=1e-4)
    assert tts_stage.planned_speed(5.0, 2.68, 1.0, 1.2, 1.3) == 1.2
    assert tts_stage.slot_seconds({"id": 1, "start": 83.42, "end": 86.10}) == 2.68
    with pytest.raises(AdapterError):
        tts_stage.slot_seconds({"id": 1, "start": 2.0, "end": 2.0})


# ---- qua dubcore.run ----


def test_cli_tts_synthesize_preview(data_dir: Path, tone: Any, run_cli: Any) -> None:
    jd = make_job(data_dir, 3, tone=tone)
    env = {"DUB_DATA_DIR": str(data_dir), "DUB_VALIDATE_JOB": "1"}
    res = run_cli(["tts", "--job-dir", str(jd)], env=env)
    assert res.returncode == 0, res.stderr
    assert not res.bad_lines and res.last["event"] == "done" and res.last["preset"] == "mock"
    with jobfile.edit(jd) as job:
        job["task_params"] = {
            "seg_00002": {"task_id": "task_k2p9x4mz", "seed": 3, "duration_mode": 2, "target_duration": 2.68}
        }
    res = run_cli(["synthesize", "--job-dir", str(jd), "--segments", "seg_00002"], env=env)
    assert res.returncode == 0, res.stderr
    assert [e["segment_id"] for e in res.of("segment_done")] == ["seg_00002"]
    assert res.last["summary"] == {"done": ["seg_00002"], "failed": []}
    task = data_dir / "voices" / "tmp" / "task_9w3c5h7e.json"
    _mk(task).write_text(
        json.dumps(
            {
                "adapter": "indextts25_vi",
                "items": [
                    {
                        "task_id": "task_9w3c5h7e",
                        "text": "Xin chào",
                        "ref_audio": str(jd / "refs" / "SPK_0.wav"),
                        "ref_text": "参考文本",
                        "seed": 42,
                        "out": str(data_dir / "voices" / "tmp" / "task_9w3c5h7e.wav"),
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    res = run_cli(["preview", "--task-file", str(task)], env=env)
    assert res.returncode == 0, res.stderr
    assert res.of("task_done")[0]["task_id"] == "task_9w3c5h7e"
    with jobfile.edit(jd) as job:
        job["segments"][0]["vi"] = "..."
        job["segments"][0]["tts_stale"] = True
    res = run_cli(["tts", "--job-dir", str(jd)], env=env)
    assert res.returncode == 15 and res.last["code"] == "TTS_FAILED"
    assert (
        res.last["details"]["segment_id"] == "seg_00001"
        and res.last["details"]["adapter_code"] == "EMPTY_TEXT"
    )
