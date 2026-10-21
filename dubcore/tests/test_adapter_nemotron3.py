"""Adapter diarize.nemotron3 không cần NeMo: kiểm tham số, đọc lượt nói, đếm kênh, lỗi nạp (docs/adr/1002).
Model thật: test_adapters_audio_models.py::test_nemotron3_cpu_finds_two_alternating_speakers (venv nemo)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from dubcore.adapters.diarize.nemotron3 import (
    MODEL_FILE,
    Nemotron3Diarizer,
    active_channels,
    limit_speakers,
    parse_segment,
)
from dubcore.core import registry
from dubcore.core.interfaces import AdapterError, SpeakerTurn


def test_registered_in_nemo_venv() -> None:
    spec = registry.get_spec("diarize", "nemotron3")
    assert spec.venv == "nemo" and spec.cls is Nemotron3Diarizer


@pytest.mark.parametrize("params", [
    {"device": "gpu"}, {"exclusive": "yes"}, {"chunk_len": 0}, {"fifo_len": -1}, {"spkcache_len": 1.5},
    {"ref_min_s": 5.0, "ref_max_s": 4.0}, {"ref_min_confidence": 2.0}, {"cpu_threads": 0}, {"model": ""},
])
def test_bad_params(params: dict) -> None:
    with pytest.raises(AdapterError) as ei:
        Nemotron3Diarizer(**params)
    assert ei.value.code == "INVALID_ADAPTER_PARAMS"


def test_capabilities() -> None:
    caps = Nemotron3Diarizer().capabilities
    assert caps.needs_gpu and caps.vram_gb > 0 and "OpenMDW" in caps.license
    assert Nemotron3Diarizer(device="cpu").capabilities.needs_gpu is False


def test_parse_segment() -> None:
    t = parse_segment("1.20 3.40 speaker_2", 10.0)
    assert (t.start, t.end, t.label) == (1.2, 3.4, "speaker_2")
    t = parse_segment((9.5, 12.0, 0), 10.0)
    assert (t.start, t.end, t.label) == (9.5, 10.0, "speaker_0")   # kẹp theo độ dài audio
    assert parse_segment("3.0 3.0 speaker_1", 10.0) is None
    assert parse_segment("bad", 10.0) is None


def test_active_channels() -> None:
    prob = np.zeros((1, 50, 8))
    prob[0, 10, 0] = 0.9
    prob[0, 20, 3] = 0.51
    prob[0, 30, 5] = 0.4
    assert active_channels(prob) == 2
    assert active_channels(np.zeros((0, 8))) == 0


def test_limit_speakers_reassigns_by_probability() -> None:
    # 10 khung x 0,1 s; kênh 0 nói nhiều, kênh 1 vừa, kênh 2 ít; lượt của kênh 2 giống kênh 1 hơn.
    prob = np.zeros((10, 3))
    prob[0:5, 0] = 0.9
    prob[5:8, 1] = 0.8
    prob[8:10, 2] = 0.7
    prob[8:10, 1] = 0.4
    turns = [SpeakerTurn(0.0, 0.5, "speaker_0"), SpeakerTurn(0.5, 0.8, "speaker_1"),
             SpeakerTurn(0.8, 1.0, "speaker_2")]
    two = limit_speakers(turns, prob, 2, 1.0)
    assert [t.label for t in two] == ["speaker_0", "speaker_1", "speaker_1"]
    one = limit_speakers(turns, prob, 1, 1.0)
    assert {t.label for t in one} == {"speaker_0"}
    assert limit_speakers(turns, prob, 3, 1.0) == turns


def test_load_without_model_is_model_load_failed(tmp_path: Path) -> None:
    adapter = Nemotron3Diarizer(model=str(tmp_path), device="cpu")
    with pytest.raises(AdapterError) as ei:
        adapter.load()
    assert ei.value.code == "MODEL_LOAD_FAILED" and MODEL_FILE in str(ei.value)


def test_diarize_before_load(tmp_path: Path) -> None:
    with pytest.raises(AdapterError) as ei:
        Nemotron3Diarizer(device="cpu").diarize(tmp_path / "x.wav", None, None, lambda *_: None)
    assert ei.value.code == "MODEL_NOT_LOADED"


def test_preset_nemotron3_on_mix(pipeline_cfg: dict) -> None:
    """Mặc định cũ (ADR 1003) giữ thành preset nemotron3 sau khi stages.diarize đổi sang moss (ADR 1005)."""
    st = registry.resolve_stage(pipeline_cfg, "diarize", "gpu12", preset="nemotron3")
    assert st["adapter"] == "nemotron3" and st["input"] == "mix"
    assert st["params"]["model"].endswith("nemotron-3-diarization")
    assert st["params"]["embedding_model"].endswith("titanet-large")
    oom = registry.resolve_stage(pipeline_cfg, "diarize", "gpu12", oom_level=1, preset="nemotron3")
    assert oom["params"]["device"] == "cpu"
    old = registry.resolve_stage(pipeline_cfg, "diarize", "gpu12", preset="pyannote")
    assert old["adapter"] == "pyannote" and old["input"] == "vocals"
    assert "embedding_model" not in old["params"] and old["params"]["model"].endswith("community-1")
    off = registry.resolve_stage(pipeline_cfg, "diarize", "gpu12",
                                 job_options={"diarize": {"enabled": False}})
    assert off["adapter"] == "single_speaker" and off["input"] == "vocals"
    for profile, adapter in (("dev", "mock"), ("cpu_debug", "single_speaker")):
        st = registry.resolve_stage(pipeline_cfg, "diarize", profile)
        assert st["adapter"] == adapter and st["input"] == "vocals"
