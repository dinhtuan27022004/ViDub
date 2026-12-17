"""Luật chung của khâu mà mọi adapter dựa vào, kiểm bằng adapter giả và điểm ngắt cố định:

- Huỷ (SIGTERM, dubcore.run đổi thành SystemExit(143)) đúng lúc file tạm vừa ghi xong mà chưa đổi tên: không
  còn file .part ở mọi chỗ ghi file của các khâu (audio_utils, separate, refs, ffmpeg_extract, ffmpeg_mix).
  Bài SIGTERM của test_contract_cli.py gửi tín hiệu theo thời gian nên không chắc rơi đúng các điểm này.
- clone_per_line với adapter TTS không có capabilities.clone_per_line (kể cả adapter không clone như
  mms_tts_vie) bị từ chối bằng INVALID_ADAPTER_PARAMS trước khi nạp model (mục [TTS] của Kiểm thử chung,
  docs/adr/0176, 0192).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

import contract_support as cs
import numpy as np
import pytest
import soundfile as sf

from dubcore.core import jobfile, progress
from dubcore.core.config import default_paths, with_default_options, with_default_run
from dubcore.core.interfaces import (
    AdapterBase,
    AdapterError,
    MixClip,
    MixInput,
    Stage,
    TTSCapabilities,
    TTSRequest,
    TTSResult,
)
from dubcore.core.interfaces import DurationControl as DC

SIGTERM_EXIT = 143


def _cancel_after(real: Callable[..., Any], calls: int = 1) -> Callable[..., Any]:
    """Bọc hàm ghi file: chạy thật rồi giả lập SIGTERM tới ngay sau lần gọi thứ `calls`."""
    count = {"n": 0}

    def wrapper(*args: Any, **kwargs: Any) -> Any:
        out = real(*args, **kwargs)
        count["n"] += 1
        if count["n"] >= calls:
            raise SystemExit(SIGTERM_EXIT)
        return out

    return wrapper


def _wav(path: Path, seconds: float = 1.0, sr: int = 44_100, channels: int = 2) -> Path:
    t = np.arange(int(seconds * sr)) / sr
    x = 0.3 * np.sin(2 * np.pi * 220 * t)
    sf.write(str(path), np.repeat(x[:, None], channels, axis=1).astype(np.float32), sr, subtype="PCM_16")
    return path


def test_write_and_resample_leave_no_part_files(work: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from dubcore.core import audio_utils

    monkeypatch.setattr(audio_utils.sf, "write", _cancel_after(sf.write))
    with pytest.raises(SystemExit):
        audio_utils.write_wav(work / "a.wav", np.zeros(100, np.float32), 24_000)
    monkeypatch.undo()
    src = _wav(work / "src.wav")
    monkeypatch.setattr(audio_utils, "run_ffmpeg", _cancel_after(audio_utils.run_ffmpeg))
    with pytest.raises(SystemExit):
        audio_utils.resample_wav(src, work / "b.wav", 16_000, 1)
    assert cs.part_files(work) == []
    assert not (work / "a.wav").exists() and not (work / "b.wav").exists()


def test_fit_stem_leaves_no_part_files(work: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from dubcore.audio import separate

    src = _wav(work / "stem.wav", sr=48_000)
    monkeypatch.setattr(separate, "run_ffmpeg", _cancel_after(separate.run_ffmpeg))
    with pytest.raises(SystemExit):
        separate.fit_stem(src, work / "vocals.wav", 44_100)
    assert cs.part_files(work) == []


def test_ref_cut_leaves_no_part_files(work: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from dubcore.audio import refs

    src = _wav(work / "vocals.wav", seconds=3.0)
    monkeypatch.setattr(refs, "run_ffmpeg", _cancel_after(refs.run_ffmpeg))
    with pytest.raises(SystemExit):
        refs.cut_and_concat(src, [refs.Span(0.5, 1.5), refs.Span(2.0, 2.5)], work / "refs" / "SPK_0.wav")
    assert cs.part_files(work) == []


@pytest.mark.parametrize("hook", ["run_ffmpeg_progress", "run_ffmpeg"], ids=["audio", "thumbnail"])
def test_extract_leaves_no_part_files(hook: str, contract_media: cs.ContractMedia, work: Path,
                                      monkeypatch: pytest.MonkeyPatch) -> None:
    from dubcore.adapters.extract import ffmpeg_extract
    from dubcore.core import registry

    monkeypatch.setattr(ffmpeg_extract, hook, _cancel_after(getattr(ffmpeg_extract, hook)))
    adapter: Any = registry.create("extract", "ffmpeg_extract", {})
    adapter.load()
    with pytest.raises(SystemExit):
        adapter.extract(contract_media.video, work / "audio", progress.null_progress)
    assert cs.part_files(work) == []


def test_mix_clip_render_leaves_no_part_files(work: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Như khâu mix gọi: thư mục làm việc là mix/ của job (RenderInput.work_dir), không phải thư mục tạm riêng
    của adapter (bị xoá cả cây khi xong)."""
    from dubcore.adapters.mix import ffmpeg_mix
    from dubcore.core import registry
    from dubcore.mix.render import RenderInput

    clip = _wav(work / "tts1.wav", seconds=1.0, sr=24_000, channels=1)
    bgm = _wav(work / "bgm.wav", seconds=4.0)
    monkeypatch.setattr(ffmpeg_mix, "run_ffmpeg", _cancel_after(ffmpeg_mix.run_ffmpeg))
    adapter: Any = registry.create("mix", "ffmpeg_mix", {})
    adapter.load()
    inp = RenderInput(background=bgm, clips=[MixClip(wav_path=clip, start=1.0, target_duration=1.2)],
                      out_audio=work / "output" / "vi_audio.wav", work_dir=work / "mix")
    assert isinstance(inp, MixInput)
    with pytest.raises(SystemExit):
        adapter.mix(inp, progress.null_progress)
    assert cs.part_files(work) == []


# ---- clone_per_line với adapter không hỗ trợ ----

def _fake_tts(record: dict[str, Any], *, clone: bool) -> type:
    from dubcore.core.registry import register

    @register(Stage.TTS, "fake_tts", venv="core")
    class FakeTTS(AdapterBase):
        """TTS giả: clone tuỳ tham số, không có clone_per_line."""

        def __init__(self) -> None:
            self.capabilities = TTSCapabilities(languages=frozenset({"vi"}), sample_rate=16_000,
                                                license="test", clone=clone, clone_per_line=False,
                                                duration_controls=frozenset({DC.NONE}))

        def load(self) -> None:
            record["loads"] = record.get("loads", 0) + 1

        def synthesize(self, req: TTSRequest) -> TTSResult:
            record.setdefault("refs", []).append(req.ref)
            x = np.concatenate([np.zeros(800), 0.3 * np.sin(np.arange(16_000) / 8.0), np.zeros(800)])
            Path(req.out_path).parent.mkdir(parents=True, exist_ok=True)
            sf.write(str(req.out_path), x.astype(np.float32), 16_000, subtype="PCM_16")
            return TTSResult(wav_path=Path(req.out_path), duration=1.0, sample_rate=16_000,
                             control=req.control)

    return FakeTTS


def _tts_cfg(env: cs.ContractEnv, job_dir: Path, command: str = "tts") -> dict[str, Any]:
    job = jobfile.load(job_dir)
    block = {"adapter": "fake_tts", "params": {}, "seed": 1234,
             "duration": dict(env.cfg["stages"]["tts"].get("duration") or {})}
    return {"interface_version": "1.0", "command": command, "stage": "tts", "profile": "dev", "device": "cpu",
            "degrade": 0, "oom_level": 0, "adapter": "fake_tts", "preset": "fake_tts",
            "job_dir": str(job_dir),
            "run": with_default_run(job.get("run"), job.get("run_no")),
            "options": with_default_options(env.cfg, job.get("options")), "stages": {"tts": block},
            "stages_default": {"tts": block}, "paths": default_paths(env.cfg),
            "models_dir": env.models_dir, "config_path": str(env.cfg_path),
            "task_params": dict(job.get("task_params") or {})}


@pytest.mark.parametrize("clone", [False, True], ids=["khong_clone", "clone"])
def test_clone_per_line_rejected_without_capability(clone: bool, job_min: cs.JobMin,
                                                    contract_env: cs.ContractEnv, work: Path,
                                                    registry_sandbox: Any) -> None:
    """Khâu tts: từ chối trước khi nạp model. Tác vụ synthesize: câu của nhân vật đó báo segment_failed với
    adapter_code INVALID_ADAPTER_PARAMS, câu của nhân vật khác vẫn sinh được."""
    from dubcore.tts import stage

    record: dict[str, Any] = {}
    _fake_tts(record, clone=clone)
    job_dir = job_min.input_for("tts", work)
    with jobfile.edit(job_dir) as job:
        job["speakers"]["SPK_1"]["voice_mode"] = "clone_per_line"
    with pytest.raises(AdapterError) as ei:
        stage.run(job_dir, _tts_cfg(contract_env, job_dir), progress.null_progress)
    assert ei.value.code == "INVALID_ADAPTER_PARAMS" and ei.value.details["speakers"] == ["SPK_1"]
    assert record.get("loads") is None, "model đã được nạp trước khi từ chối"
    job = jobfile.load(job_dir)
    ids = {s["speaker"]: jobfile.seg_id(s["id"]) for s in job["segments"]}
    channel = progress.MemoryChannel("tts")
    outcome = stage.run_task("synthesize", job_dir, _tts_cfg(contract_env, job_dir, "synthesize"),
                             [ids["SPK_0"], ids["SPK_1"]], channel)
    assert outcome.done == [ids["SPK_0"]] and outcome.failed == [ids["SPK_1"]]
    [failed] = channel.of("segment_failed")
    assert failed["error"]["details"]["adapter_code"] == "INVALID_ADAPTER_PARAMS"
    assert failed["error"]["details"]["segment_id"] == ids["SPK_1"]
