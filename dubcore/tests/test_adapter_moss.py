"""Adapter diarize.moss không cần gói moss/torch: kiểm tham số, đọc kết quả, giới hạn người nói, lỗi nạp
(docs/adr/1005). Model thật: test_adapters_audio_models.py::test_moss_finds_two_alternating_speakers
(venv moss)."""

from __future__ import annotations

from pathlib import Path

import pytest

from dubcore.adapters.diarize.moss import MossDiarizer, limit_speakers, parse_turns
from dubcore.core import registry
from dubcore.core.interfaces import AdapterError, SpeakerTurn


def test_registered_in_moss_venv() -> None:
    spec = registry.get_spec("diarize", "moss")
    assert spec.venv == "moss" and spec.cls is MossDiarizer


@pytest.mark.parametrize("params", [
    {"device": "gpu"}, {"exclusive": "yes"}, {"max_new_tokens": 10}, {"max_new_tokens": True},
    {"ref_min_s": 5.0, "ref_max_s": 4.0}, {"ref_min_confidence": 2.0}, {"cpu_threads": 0}, {"model": ""},
])
def test_bad_params(params: dict) -> None:
    with pytest.raises(AdapterError) as ei:
        MossDiarizer(**params)
    assert ei.value.code == "INVALID_ADAPTER_PARAMS"


def test_capabilities() -> None:
    caps = MossDiarizer().capabilities
    assert caps.needs_gpu and caps.vram_gb > 0 and "Apache-2.0" in caps.license
    assert MossDiarizer(device="cpu").capabilities.needs_gpu is False


def test_parse_turns_reads_segments_in_order() -> None:
    text = ("[5.84][S01] Get us out of here![7.56][7.56][S02] I don't have a free hand.[10.03]"
            "[11.03][S01] Just keep swinging![12.24]")
    turns = parse_turns(text)
    assert [(t.start, t.end, t.label) for t in turns] == [
        (5.84, 7.56, "S01"), (7.56, 10.03, "S02"), (11.03, 12.24, "S01")]


def test_parse_turns_skips_broken_and_clamps() -> None:
    text = ("[1.0][S01] ok[2.0]"           # bình thường
            "[3.0][S02] ngược[2.5]"        # mốc ngược: bỏ
            "[4.0][S03] cụt"               # thiếu mốc kết thúc: đóng tại mốc bắt đầu của đoạn sau
            "[5.0][S01] cuối[12.0]"        # vượt độ dài file: kẹp về 10 s
            "[11.0][S02] dở dang")         # đoạn cuối không có mốc kết thúc: bỏ
    turns = parse_turns(text, duration=10.0)
    assert [(t.start, t.end, t.label) for t in turns] == [
        (1.0, 2.0, "S01"), (4.0, 5.0, "S03"), (5.0, 10.0, "S01")]
    assert parse_turns("") == [] and parse_turns("không có mốc nào") == []


def test_limit_speakers_moves_minor_speaker_to_nearest_kept() -> None:
    turns = [SpeakerTurn(0, 5, "S01"), SpeakerTurn(5, 6, "S03"), SpeakerTurn(10, 14, "S02"),
             SpeakerTurn(14.5, 15, "S04")]
    out = limit_speakers(turns, 2)
    assert [t.label for t in out] == ["S01", "S01", "S02", "S02"]
    assert limit_speakers(turns, 4) == turns


def test_load_fails_without_model_files(tmp_path: Path) -> None:
    d = tmp_path / "moss"
    d.mkdir()
    (d / "config.json").write_text("{}")
    with pytest.raises(AdapterError) as ei:
        MossDiarizer(model=str(d), device="cpu").load()
    assert ei.value.code == "MODEL_LOAD_FAILED" and "modeling_moss_transcribe_diarize.py" in str(ei.value)


def test_diarize_needs_load(tmp_path: Path) -> None:
    with pytest.raises(AdapterError) as ei:
        MossDiarizer(device="cpu").diarize(tmp_path / "x.wav", None, None, lambda *_: None)
    assert ei.value.code == "MODEL_NOT_LOADED"


def test_default_stage_is_moss_on_vocals(pipeline_cfg: dict) -> None:
    st = registry.resolve_stage(pipeline_cfg, "diarize", "gpu12")
    assert st["adapter"] == "moss" and st["input"] == "vocals" and st["params"]["exclusive"] is True
    assert st["params"]["model"].endswith("moss-transcribe-diarize")
    assert registry.resolve_stage(pipeline_cfg, "diarize", "gpu12", oom_level=1)["params"]["device"] == "cpu"
    off = registry.resolve_stage(pipeline_cfg, "diarize", "gpu12",
                                 job_options={"diarize": {"enabled": False}})
    assert off["adapter"] == "single_speaker"
