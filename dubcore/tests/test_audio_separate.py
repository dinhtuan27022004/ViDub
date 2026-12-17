"""Khâu separate và adapter mock separate (profile dev) trên audio tổng hợp."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterator

import media_builder as mb
import numpy as np
import pytest
import soundfile as sf

from dubcore.adapters.mock.separate import MockSeparator
from dubcore.audio import separate
from dubcore.core import jobfile, registry
from dubcore.core.interfaces import (
    AdapterBase,
    AdapterError,
    Capabilities,
    SeparationResult,
    Separator,
    Stage,
    StageError,
    stage_error,
)
from dubcore.core.progress import MemoryChannel

pytestmark = pytest.mark.skipif(not mb.HAVE_FFMPEG, reason="cần ffmpeg và ffprobe")

DUR = 8.0
LINES = [mb.Line(0.5, 2.5, 140), mb.Line(4.0, 3.0, 220)]


@pytest.fixture(scope="module")
def work(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    yield from mb.fast_tmpdir(tmp_path_factory.mktemp("separate"))


def _job_with_source(work: Path, name: str, data: np.ndarray, sr: int = mb.SR) -> Path:
    job_dir = mb.new_job(work / name)
    mb.write_wav(job_dir / jobfile.AUDIO_44K, data, sr)
    job = jobfile.load(job_dir)
    job["audio"] = {"source_16k": jobfile.AUDIO_16K, "source_44k": jobfile.AUDIO_44K, "thumbnail": None}
    jobfile.save(job_dir, job)
    return job_dir


def _run(job_dir: Path, pipeline_cfg: dict[str, Any], cfg: dict[str, Any] | None = None) -> MemoryChannel:
    ch = MemoryChannel("separate")
    separate.run(job_dir, cfg or mb.build_stage_cfg(pipeline_cfg, "separate", job_dir), ch)
    return ch


def test_mock_separate_stems_reconstruct_source(work: Path, pipeline_cfg: dict[str, Any]) -> None:
    mix = mb.dialogue(LINES, DUR, music_amp=0.08)
    job_dir = _job_with_source(work, "recon", mix)
    ch = _run(job_dir, pipeline_cfg)
    job = jobfile.load(job_dir)
    assert job["vocals"] == "stems/vocals.wav" and job["background"] == "stems/bgm.wav"
    src, sr = sf.read(str(job_dir / jobfile.AUDIO_44K), dtype="float64")
    voc, vsr = sf.read(str(job_dir / jobfile.VOCALS), dtype="float64")
    bgm, bsr = sf.read(str(job_dir / jobfile.BACKGROUND), dtype="float64")
    for path in (jobfile.VOCALS, jobfile.BACKGROUND):
        info = sf.info(str(job_dir / path))
        assert (info.samplerate, info.channels) == (44_100, 2)
        assert abs(info.duration - DUR) <= 0.010
    assert vsr == bsr == sr and voc.shape == bgm.shape == src.shape
    assert mb.snr_db(src, voc + bgm) > 20.0     # contract test của khâu separate
    assert mb.snr_db(src, voc + bgm) > 60.0     # mock tách bằng phép trừ nên gần như dựng lại đúng
    # lời nằm ở vocals, bass của nhạc nằm ở bgm
    speech = slice(int(1.0 * sr), int(2.5 * sr))
    assert mb.band_db(voc[speech], sr, 400, 3000) > mb.band_db(bgm[speech], sr, 400, 3000) + 15
    quiet = slice(int(3.2 * sr), int(3.9 * sr))   # chỉ có nhạc
    assert mb.band_db(bgm[quiet], sr, 30, 100) > mb.band_db(voc[quiet], sr, 30, 100) + 30
    assert ch.of("progress")[-1]["progress"] == 1.0
    assert not list((job_dir / "stems").glob("*.part"))


def test_mock_separate_is_deterministic(work: Path, pipeline_cfg: dict[str, Any]) -> None:
    mix = mb.dialogue(LINES, DUR)
    a = _job_with_source(work, "det_a", mix)
    b = _job_with_source(work, "det_b", mix)
    _run(a, pipeline_cfg)
    _run(b, pipeline_cfg)
    _run(b, pipeline_cfg)   # chạy lại cùng job cho cùng kết quả
    for rel in (jobfile.VOCALS, jobfile.BACKGROUND):
        assert (a / rel).read_bytes() == (b / rel).read_bytes()


def test_mock_separate_keeps_full_scale_residue(work: Path) -> None:
    """Gốc sát 0 dBFS: stem có thể vượt [-1, 1] (vọt lố Gibbs), adapter ghi float để vocals + bgm vẫn bằng
    gốc thay vì cắt đỉnh."""
    sr = mb.SR
    t = np.arange(int(1.0 * sr)) / sr
    x = (0.99 * np.sign(np.sin(2 * np.pi * 300 * t))).astype(np.float32)   # sóng vuông: lọc dải gây vọt lố
    src = mb.write_wav(work / "square.wav", np.stack([x, x], 1))
    with MockSeparator() as sep:
        res = sep.separate(src, work / "square_stems", lambda f, m: None)
    subtypes = {sf.info(str(p)).subtype for p in (res.vocals, res.background)}
    assert "FLOAT" in subtypes
    s, _ = sf.read(str(src), dtype="float64")
    v, _ = sf.read(str(res.vocals), dtype="float64")
    b, _ = sf.read(str(res.background), dtype="float64")
    assert mb.snr_db(s, v + b) > 40.0


def test_mock_separator_validation(work: Path) -> None:
    assert isinstance(MockSeparator(), Separator)
    for bad in ({"low_hz": 5000.0, "high_hz": 300.0}, {"high_hz": 30000.0}):
        with pytest.raises(AdapterError) as ei:
            registry.create("separate", "mock", bad)
        assert ei.value.code == "INVALID_ADAPTER_PARAMS"
    src = mb.write_wav(work / "48k.wav", np.zeros((4800, 2), np.float32), 48_000)
    with MockSeparator() as sep, pytest.raises(AdapterError):
        sep.separate(src, work / "x", lambda f, m: None)
    with pytest.raises(AdapterError) as ei:
        MockSeparator().separate(src, work / "x", lambda f, m: None)   # chưa load
    assert ei.value.code == "MODEL_NOT_LOADED"


class _OddSeparator(AdapterBase):
    """Adapter giả ghi stem sai tên, sai tần số, mono, dài lệch: khâu phải đưa về chuẩn."""

    def __init__(self) -> None:
        self.capabilities = Capabilities(languages=frozenset({"en"}), sample_rate=48_000, license="test")

    def load(self) -> None:
        pass

    def separate(self, audio: Path, out_dir: Path, progress: Any) -> SeparationResult:
        x, _ = sf.read(str(audio), dtype="float32", always_2d=True)
        n48 = int(len(x) * 48_000 / 44_100) + 960     # dư 20 ms
        mono = np.resize(x.mean(axis=1), n48)
        sub = out_dir / "htdemucs" / "source_44k"
        sub.mkdir(parents=True, exist_ok=True)
        sf.write(str(sub / "vocals.wav"), 0.5 * mono, 48_000)
        sf.write(str(sub / "no_vocals.wav"), 0.25 * mono, 48_000)
        return SeparationResult(vocals=sub / "vocals.wav", background=sub / "no_vocals.wav")


def test_separate_stage_normalizes_adapter_output(work: Path, pipeline_cfg: dict[str, Any],
                                                   registry_sandbox: Any) -> None:
    registry_sandbox.register(Stage.SEPARATE, "odd", venv="core")(_OddSeparator)
    job_dir = _job_with_source(work, "odd", mb.dialogue(LINES, DUR))
    cfg = mb.build_stage_cfg(pipeline_cfg, "separate", job_dir)
    cfg["stages"]["separate"] = {"adapter": "odd", "params": {}}
    _run(job_dir, pipeline_cfg, cfg)
    src_frames = sf.info(str(job_dir / jobfile.AUDIO_44K)).frames
    for rel in (jobfile.VOCALS, jobfile.BACKGROUND):
        info = sf.info(str(job_dir / rel))
        assert (info.samplerate, info.channels, info.frames) == (44_100, 2, src_frames)
    assert not (job_dir / "stems/htdemucs").exists()   # thư mục rỗng của adapter được dọn
    assert jobfile.load(job_dir)["background"] == "stems/bgm.wav"


def test_separate_missing_inputs(work: Path, pipeline_cfg: dict[str, Any]) -> None:
    job_dir = mb.new_job(work / "noaudio")
    with pytest.raises(StageError) as ei:
        _run(job_dir, pipeline_cfg)
    assert ei.value.code == "STAGE_FAILED" and stage_error("separate", ei.value)[1] == 1


def test_fit_stem_pads_and_trims(work: Path) -> None:
    src = mb.write_wav(work / "short.wav", np.full((1000, 2), 0.1, np.float32))
    dst = work / "fit.wav"
    separate.fit_stem(src, dst, 1500)
    data, sr = sf.read(str(dst), dtype="float32")
    assert sr == 44_100 and data.shape == (1500, 2) and np.all(data[1000:] == 0)
    assert not src.exists()   # bản gốc khác tên bị bỏ
    separate.fit_stem(dst, dst, 700)
    assert sf.info(str(dst)).frames == 700


def test_mock_separate_block_size_does_not_change_result(work: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from dubcore.adapters.mock import separate as mock_sep

    src = mb.write_wav(work / "blocks.wav", mb.dialogue(LINES, 3.0))
    with MockSeparator() as sep:
        whole = sep.separate(src, work / "blocks_whole", lambda f, m: None)
    monkeypatch.setattr(mock_sep, "BLOCK_FRAMES", 5000)   # nhiều khối, khối không chia hết bước nào
    with MockSeparator() as sep:
        small = sep.separate(src, work / "blocks_small", lambda f, m: None)
    for a, b in ((whole.vocals, small.vocals), (whole.background, small.background)):
        x, _ = sf.read(str(a), dtype="int16")
        y, _ = sf.read(str(b), dtype="int16")
        assert np.max(np.abs(x.astype(np.int32) - y.astype(np.int32))) <= 1


def test_bandpass_kernel_response() -> None:
    from dubcore.adapters.mock.separate import bandpass_kernel

    h = bandpass_kernel(44_100, 250.0, 3800.0)
    resp = np.abs(np.fft.rfft(h, 1 << 16))
    freqs = np.fft.rfftfreq(1 << 16, 1 / 44_100)
    def at(f: float) -> float:
        return float(20 * np.log10(resp[np.argmin(np.abs(freqs - f))] + 1e-12))
    assert abs(at(1000)) < 0.1 and abs(at(3000)) < 0.1      # dải lời giữ nguyên
    assert at(80) < -60 and at(45) < -60 and at(8000) < -60  # bass và hi-hat bị chặn
    assert np.allclose(h, h[::-1])                          # đối xứng: pha tuyến tính
