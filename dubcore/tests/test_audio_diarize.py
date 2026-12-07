"""Khâu diarize: gán người nói, tách câu hai người, cờ overlap, khối speakers, single_speaker và mock."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterator

import media_builder as mb
import numpy as np
import pytest
import soundfile as sf

from dubcore.adapters.diarize.single_speaker import SingleSpeaker
from dubcore.adapters.mock.diarize import MockDiarizer, speaker_count
from dubcore.audio import diarize, run_diarization
from dubcore.audio.diarize import assign_speakers, label_for, overlap_ids
from dubcore.core import jobfile, registry
from dubcore.core.interfaces import AdapterError, Diarizer, SpeakerTurn, StageError, stage_error
from dubcore.core.progress import MemoryChannel

pytestmark = pytest.mark.skipif(not mb.HAVE_FFMPEG, reason="cần ffmpeg và ffprobe")

T = SpeakerTurn


def _seg(sid: int, start: float, end: float, text: str | None = None, words: list[str] | None = None,
         conf: float = 0.9) -> dict[str, Any]:
    toks = words if words is not None else (text or "").split()
    step = (end - start) / max(1, len(toks))
    ws = [{"w": w, "start": round(start + i * step, 2), "end": round(start + (i + 1) * step, 2)}
          for i, w in enumerate(toks)]
    return {"id": sid, "start": start, "end": end, "text": text if text is not None else " ".join(toks),
            "words": ws, "asr_confidence": conf, "flags": {"low_confidence": False}}


# ---- gán người nói (thuần Python) ----


def test_labels_follow_total_speech_then_first_appearance() -> None:
    segs = [_seg(1, 0.5, 2.0, "a b"), _seg(2, 3.0, 9.0, "c d e"), _seg(3, 9.5, 10.5, "f")]
    turns = [T(0.0, 2.5, "A"), T(2.8, 9.2, "B"), T(9.3, 11.0, "A")]
    out = assign_speakers(segs, turns)
    assert [s["speaker"] for s in out] == ["SPK_1", "SPK_0", "SPK_1"]   # B nói 6 s, A nói 2,5 s
    tie = assign_speakers([_seg(1, 0.0, 2.0, "x"), _seg(2, 3.0, 5.0, "y")], [T(0, 2.5, "Z"), T(2.6, 6, "Y")])
    assert [s["speaker"] for s in tie] == ["SPK_0", "SPK_1"]            # bằng nhau: ai nói trước là SPK_0


def test_segment_with_two_speakers_is_split_by_words() -> None:
    text = "Hello there my friend. Fine thanks and you?"
    seg = _seg(7, 1.0, 9.0, text)
    others = [_seg(3, 0.0, 0.8, "before"), _seg(12, 9.5, 10.0, "after")]
    turns = [T(0.0, 5.0, "A"), T(5.0, 10.0, "B")]
    out = assign_speakers([seg, *others], turns)
    pieces = [s for s in out if s["id"] in (7, 13)]
    assert [p["id"] for p in pieces] == [7, 13]                 # câu mới nhận id lớn nhất + 1
    first, second = pieces
    assert first["text"] == "Hello there my friend." and second["text"] == "Fine thanks and you?"
    assert first["start"] == 1.0 and first["end"] == first["words"][-1]["end"]
    assert second["start"] == second["words"][0]["start"] and second["end"] == 9.0
    assert first["speaker"] != second["speaker"]
    assert [w["w"] for w in first["words"] + second["words"]] == text.split()
    assert first["asr_confidence"] == second["asr_confidence"] == 0.9
    assert out == sorted(out, key=lambda s: s["start"])


def test_split_keeps_chinese_punctuation() -> None:
    seg = _seg(1, 0.0, 4.0, "你怎么现在才来？路上堵车了。",
               words=["你", "怎么", "现在", "才", "来", "路上", "堵车", "了"])
    out = assign_speakers([seg], [T(0.0, 2.5, "A"), T(2.5, 4.0, "B")])
    assert [s["text"] for s in out] == ["你怎么现在才来？", "路上堵车了。"]


def test_short_intrusion_does_not_split() -> None:
    seg = _seg(1, 0.0, 6.0, "one two three four five six")   # mỗi từ 1 s
    out = assign_speakers([seg], [T(0.0, 2.5, "A"), T(2.5, 3.3, "B"), T(3.3, 6.0, "A")])
    assert len(out) == 1 and out[0]["speaker"] == "SPK_0" and out[0]["id"] == 1


def test_no_turns_and_far_turns() -> None:
    segs = [_seg(1, 0.0, 1.0, "a"), _seg(2, 5.0, 6.0, "b")]
    assert {s["speaker"] for s in assign_speakers(segs, [])} == {"SPK_0"}
    assert label_for(5.0, 6.0, [T(0.0, 1.0, "A"), T(7.0, 8.0, "B")]) == "B"   # không chồng: lượt gần nhất
    assert label_for(0.0, 1.0, []) == "SPEAKER_00"
    out = assign_speakers(segs, [T(1.0, 1.0, "bad"), T(0.0, 1.2, "A")])     # lượt rỗng bị bỏ
    assert {s["speaker"] for s in out} == {"SPK_0"}


def test_overlap_ids() -> None:
    segs = [{"id": 1, "start": 0.0, "end": 3.0}, {"id": 2, "start": 2.5, "end": 4.0},
            {"id": 3, "start": 4.0, "end": 5.0}, {"id": 4, "start": 4.995, "end": 6.0},
            {"id": 5, "start": 1.0, "end": 1.5}]
    assert overlap_ids(segs) == {1, 2, 5}   # chạm nhau hoặc chồng dưới 10 ms thì không tính


def test_speaker_count() -> None:
    assert speaker_count(2, None, None) == 2
    assert speaker_count(2, 3, None) == 3 and speaker_count(2, None, 1) == 1 and speaker_count(5, 1, 3) == 3


# ---- khâu (mock, single_speaker) ----

DUR = 16.5
LINES = [mb.Line(0.5, 3.0, 130), mb.Line(5.0, 2.5, 230), mb.Line(9.0, 3.5, 130), mb.Line(14.0, 2.0, 230)]


@pytest.fixture(scope="module")
def work(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    yield from mb.fast_tmpdir(tmp_path_factory.mktemp("diarize"))


@pytest.fixture(scope="module")
def vocals(work: Path) -> Path:
    return mb.write_wav(work / "vocals.wav", mb.dialogue(LINES, DUR, music_amp=None))


def _segments() -> list[dict[str, Any]]:
    out = []
    for i, ln in enumerate(LINES, start=1):
        words = [f"line{i}w{k}" for k in range(int(ln.duration * 2))]
        seg = _seg(i, ln.start, ln.end, " ".join(words) + ".", words=[*words[:-1], words[-1] + "."])
        out.append(seg)
    return out


def _job(work: Path, name: str, vocals_src: Path, **fields: Any) -> Path:
    job_dir = mb.new_job(work / name, **fields)
    (job_dir / "stems").mkdir(exist_ok=True)
    (job_dir / jobfile.VOCALS).write_bytes(vocals_src.read_bytes())
    job = jobfile.load(job_dir)
    job.update(vocals=jobfile.VOCALS, background=jobfile.BACKGROUND, duration=DUR, source_lang="en",
               detected_lang="en", detected_lang_prob=0.99)
    job.setdefault("segments", [])
    if not job["segments"]:
        job["segments"] = _segments()
    jobfile.save(job_dir, job)
    return job_dir


def _run(job_dir: Path, pipeline_cfg: dict[str, Any]) -> MemoryChannel:
    ch = MemoryChannel("diarize")
    diarize.run(job_dir, mb.build_stage_cfg(pipeline_cfg, "diarize", job_dir), ch)
    return ch


def test_diarize_stage_with_mock(work: Path, vocals: Path, pipeline_cfg: dict[str, Any]) -> None:
    job_dir = _job(work, "mock", vocals, address_matrix={"version": 2, "self_terms": {}, "cells": []})
    (job_dir / "refs/lines").mkdir(parents=True)
    (job_dir / "refs/SPK_7.wav").write_bytes(b"stale")
    (job_dir / "refs/lines/3.wav").write_bytes(b"line ref")
    ch = _run(job_dir, pipeline_cfg)
    job = jobfile.load(job_dir, validate=True)
    segs = job["segments"]
    # mock đổi người nói ở mỗi khoảng lặng dài
    assert [s["speaker"] for s in segs] == ["SPK_0", "SPK_1", "SPK_0", "SPK_1"]
    assert all(s["flags"] == {"low_confidence": False, "overlap": False, "speaker_conflict": False} for s in segs)
    assert all(s["addressee"] is None for s in segs) and job["address_matrix"] is None
    speakers = job["speakers"]
    assert list(speakers) == ["SPK_0", "SPK_1"]
    for label, spk in speakers.items():
        assert spk["name"] == label and spk["voice_mode"] == "clone" and spk["voice_id"] is None
        assert spk["ref_audio"] == f"refs/{label}.wav"
        assert spk["ref_source"] == "auto" and spk["ref_lang"] == "en"
        info = sf.info(str(job_dir / spk["ref_audio"]))
        assert (info.samplerate, info.channels) == (24_000, 1)
        assert 3.0 <= spk["ref_duration"] <= 10.0 and abs(info.duration - spk["ref_duration"]) <= 0.01
        own = [s for s in segs if s["speaker"] == label]
        others = [s for s in segs if s["speaker"] != label]
        for sp in spk["ref_spans"]:   # chỉ gồm câu của chính nhân vật, không chồng câu người khác
            assert any(s["start"] - 0.01 <= sp["start"] < sp["end"] <= s["end"] + 0.01 for s in own)
            assert all(sp["end"] <= o["start"] or sp["start"] >= o["end"] for o in others)
        assert spk["ref_text"] and set(spk["ref_text"].replace(".", "").split()) <= {
            w["w"].rstrip(".") for s in own for w in s["words"]}
        assert spk["segment_count"] == len(own)
        assert spk["total_speech"] == pytest.approx(sum(s["end"] - s["start"] for s in own), abs=0.01)
    assert speakers["SPK_0"]["gender"] == "male" and speakers["SPK_1"]["gender"] == "female"
    assert not (job_dir / "refs/SPK_7.wav").exists() and (job_dir / "refs/lines/3.wav").exists()
    assert ch.of("progress")[-1]["progress"] == 1.0


def test_diarize_input_mix_uses_source_16k_but_refs_from_vocals(work: Path, vocals: Path,
                                                                 pipeline_cfg: dict[str, Any]) -> None:
    """stages.diarize.input = mix: bộ tách người nói nghe audio/source_16k.wav (ở đây là im lặng, nên mock
    không thấy lượt nào và mọi câu thành một người), mẫu giọng vẫn cắt từ stems/vocals.wav (ADR 1002)."""
    job_dir = _job(work, "input_mix", vocals)
    (job_dir / "audio").mkdir(exist_ok=True)
    sf.write(str(job_dir / jobfile.AUDIO_16K), np.zeros(int(DUR * 16_000), np.float32), 16_000)
    cfg = mb.build_stage_cfg(pipeline_cfg, "diarize", job_dir)
    cfg["stages"]["diarize"]["input"] = "mix"
    diarize.run(job_dir, cfg, MemoryChannel("diarize"))
    job = jobfile.load(job_dir, validate=True)
    assert {s["speaker"] for s in job["segments"]} == {"SPK_0"}
    assert job["speakers"]["SPK_0"]["ref_audio"] == "refs/SPK_0.wav"
    assert sf.info(str(job_dir / "refs/SPK_0.wav")).duration > 1.0     # có tiếng: cắt từ vocals
    cfg["stages"]["diarize"]["input"] = "vocals"
    diarize.run(job_dir, cfg, MemoryChannel("diarize"))
    assert {s["speaker"] for s in jobfile.load(job_dir)["segments"]} == {"SPK_0", "SPK_1"}


def test_diarize_input_errors(work: Path, vocals: Path, pipeline_cfg: dict[str, Any]) -> None:
    job_dir = _job(work, "input_bad", vocals)
    cfg = mb.build_stage_cfg(pipeline_cfg, "diarize", job_dir)
    cfg["stages"]["diarize"]["input"] = "mix"          # chưa có audio/source_16k.wav
    with pytest.raises(StageError, match="source_16k"):
        diarize.run(job_dir, cfg, MemoryChannel("diarize"))
    cfg["stages"]["diarize"]["input"] = "stereo"
    with pytest.raises(StageError, match="mix hoặc vocals"):
        diarize.run(job_dir, cfg, MemoryChannel("diarize"))


def test_diarize_default_voice_from_library(work: Path, vocals: Path, pipeline_cfg: dict[str, Any]) -> None:
    job_dir = _job(work, "voice", vocals, options={"tts": {"default_voice": "voice_3h8d1x7k"}})
    _run(job_dir, pipeline_cfg)
    for spk in jobfile.load(job_dir, validate=True)["speakers"].values():
        assert spk["voice_mode"] == "voice" and spk["voice_id"] == "voice_3h8d1x7k"
        assert spk["ref_audio"]   # mẫu giọng vẫn được cắt để đổi lại clone sau này


def test_diarize_disabled_uses_single_speaker(work: Path, vocals: Path, pipeline_cfg: dict[str, Any]) -> None:
    job_dir = _job(work, "single", vocals, options={"diarize": {"enabled": False}})
    cfg = mb.build_stage_cfg(pipeline_cfg, "diarize", job_dir)
    assert cfg["stages"]["diarize"]["adapter"] == "single_speaker"
    diarize.run(job_dir, cfg, MemoryChannel("diarize"))
    job = jobfile.load(job_dir, validate=True)
    assert {s["speaker"] for s in job["segments"]} == {"SPK_0"} and list(job["speakers"]) == ["SPK_0"]
    spk = job["speakers"]["SPK_0"]
    assert 5.0 <= spk["ref_duration"] <= 10.0 and spk["segment_count"] == 4


def test_diarize_respects_max_speakers(work: Path, vocals: Path, pipeline_cfg: dict[str, Any]) -> None:
    job_dir = _job(work, "max1", vocals, options={"diarize": {"enabled": True, "max_speakers": 1}})
    _run(job_dir, pipeline_cfg)
    assert list(jobfile.load(job_dir)["speakers"]) == ["SPK_0"]


def test_diarize_overlap_flags_and_split(work: Path, vocals: Path, pipeline_cfg: dict[str, Any]) -> None:
    segs = _segments()
    segs[1]["start"], segs[1]["end"] = 3.0, 7.5     # câu 2 chồng lên cuối câu 1
    segs[1]["words"][0]["start"] = 3.0
    job_dir = _job(work, "overlap", vocals, segments=segs)
    _run(job_dir, pipeline_cfg)
    flags = {s["id"]: s["flags"]["overlap"] for s in jobfile.load(job_dir, validate=True)["segments"]}
    assert flags[1] and flags[2] and not flags[3] and not flags[4]


def test_diarize_errors(work: Path, vocals: Path, pipeline_cfg: dict[str, Any]) -> None:
    empty = _job(work, "empty", vocals)
    job = jobfile.load(empty)
    job["segments"] = []
    jobfile.save(empty, job)
    with pytest.raises(StageError) as ei:
        _run(empty, pipeline_cfg)
    assert stage_error("diarize", ei.value) == (
        {"code": "STAGE_FAILED", "message": ei.value.args[0], "details": {"adapter_code": "STAGE_FAILED"}}, 1)
    novocals = mb.new_job(work / "novocals", segments=_segments())
    with pytest.raises(StageError):
        _run(novocals, pipeline_cfg)


def test_run_diarization_loads_and_unloads(vocals: Path) -> None:
    calls: list[str] = []

    class Spy(MockDiarizer):
        def load(self) -> None:
            calls.append("load")
            super().load()

        def unload(self) -> None:
            calls.append("unload")
            super().unload()

    out = run_diarization(Spy(), str(vocals), _segments())
    assert calls == ["load", "unload"] and [s["speaker"] for s in out] == ["SPK_0", "SPK_1", "SPK_0", "SPK_1"]


def test_diarizer_adapters_contract(vocals: Path) -> None:
    for name, cls in (("mock", MockDiarizer), ("single_speaker", SingleSpeaker)):
        spec = registry.get_spec("diarize", name)
        assert spec.venv == "core" and spec.cls is cls
        adapter = registry.create("diarize", name, {"ref_min_s": 4.0, "ref_max_s": 10.0})
        assert isinstance(adapter, Diarizer) and not adapter.capabilities.needs_gpu
        with pytest.raises(AdapterError) as ei:
            registry.create("diarize", name, {"ref_min_s": 12.0, "ref_max_s": 10.0})
        assert ei.value.code == "INVALID_ADAPTER_PARAMS"
    with SingleSpeaker() as single:
        turns = single.diarize(vocals, None, None, lambda f, m: None)
    assert len(turns) == 1 and turns[0].start == 0.0 and turns[0].end == pytest.approx(DUR)
    with MockDiarizer(num_speakers=3) as mock:
        labels = [t.label for t in mock.diarize(vocals, None, None, lambda f, m: None)]
    assert labels == ["SPEAKER_00", "SPEAKER_01", "SPEAKER_02", "SPEAKER_00"]
    with pytest.raises(AdapterError):
        MockDiarizer().diarize(vocals, None, None, lambda f, m: None)


def test_diarize_rerun_is_idempotent_and_turns_do_not_overlap(work: Path, vocals: Path,
                                                               pipeline_cfg: dict[str, Any]) -> None:
    job_dir = _job(work, "again", vocals)
    _run(job_dir, pipeline_cfg)
    first = jobfile.load(job_dir)
    refs = {p.name: p.read_bytes() for p in (job_dir / "refs").glob("SPK_*.wav")}
    _run(job_dir, pipeline_cfg)
    assert jobfile.load(job_dir) == first
    assert {p.name: p.read_bytes() for p in (job_dir / "refs").glob("SPK_*.wav")} == refs
    with MockDiarizer() as mock:
        turns = mock.diarize(vocals, None, None, lambda f, m: None)
    assert all(a.end <= b.start for a, b in zip(turns, turns[1:]))   # như chế độ exclusive
