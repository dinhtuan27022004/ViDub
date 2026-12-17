"""Khâu asr: run_asr (asr + bước con align), adapter mock asr/align, ghi job.json."""

from __future__ import annotations

import math
import sys
import types
from pathlib import Path
from typing import Any, Iterator

import media_builder as mb
import numpy as np
import pytest
import soundfile as sf

from dubcore.adapters.mock.align import MockAligner, even_words
from dubcore.adapters.mock.asr import MockASR, placeholder_text
from dubcore.audio import asr as asr_stage
from dubcore.audio.asr import run_asr
from dubcore.core import jobfile, registry
from dubcore.core.interfaces import (
    ASR,
    AdapterBase,
    AdapterError,
    Aligner,
    AsrResult,
    Capabilities,
    Segment,
    StageError,
    Word,
    stage_error,
)
from dubcore.core.progress import MemoryChannel

pytestmark = pytest.mark.skipif(not mb.HAVE_FFMPEG, reason="cần ffmpeg và ffprobe")

DUR = 12.0
LINES = [mb.Line(0.5, 2.0, 140, 0.3), mb.Line(3.5, 3.0, 220, 0.3), mb.Line(7.5, 3.5, 140, 0.06)]


@pytest.fixture(scope="module")
def work(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    yield from mb.fast_tmpdir(tmp_path_factory.mktemp("asr"))


@pytest.fixture(scope="module")
def vocals(work: Path) -> Path:
    return mb.write_wav(work / "vocals.wav", mb.dialogue(LINES, DUR, music_amp=None))


def test_run_asr_with_mock_adapters(vocals: Path) -> None:
    ch = MemoryChannel("asr")
    out = run_asr(MockASR(), MockAligner(), str(vocals), "auto", ch)
    assert out["language"] == "en" and out["language_prob"] == pytest.approx(0.99)
    segs = out["segments"]
    assert [s["id"] for s in segs] == list(range(1, len(segs) + 1)) == [1, 2, 3]
    for want, s in zip(LINES, segs):
        assert s["start"] == pytest.approx(want.start, abs=0.05)
        assert s["end"] == pytest.approx(want.end, abs=0.05)
        assert 0 <= s["start"] < s["end"] <= DUR
        assert s["text"] and s["words"]
        assert all(s["start"] <= w["start"] <= w["end"] <= s["end"] for w in s["words"])
        assert [w["start"] for w in s["words"]] == sorted(w["start"] for w in s["words"])
        assert all(round(v, 2) == v for v in (s["start"], s["end"]))
    assert segs == sorted(segs, key=lambda s: s["start"])
    assert segs[2]["asr_confidence"] < 0.6 < segs[0]["asr_confidence"]   # câu nhỏ hơn khoảng 14 dB
    progress = [e["progress"] for e in ch.of("progress")]
    assert progress == sorted(progress) and progress[-1] == 1.0


def test_run_asr_chinese_words_by_character(vocals: Path) -> None:
    out = run_asr(MockASR(), MockAligner(), str(vocals), "zh")
    assert out["language"] == "zh" and out["language_prob"] == 1.0
    seg = out["segments"][0]
    assert seg["text"].endswith("。") and all(len(w["w"]) == 1 for w in seg["words"])
    assert "".join(w["w"] for w in seg["words"]) == seg["text"].rstrip("。")


def test_run_asr_groups_chinese_words_with_jieba(vocals: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = types.ModuleType("jieba")

    def lcut(text: str) -> list[str]:   # tách hai chữ một từ, dấu câu riêng
        body = text.rstrip("。")
        return [body[i:i + 2] for i in range(0, len(body), 2)] + ["。"]

    fake.lcut = lcut  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "jieba", fake)
    seg = run_asr(MockASR(), MockAligner(), str(vocals), "zh")["segments"][0]
    assert all(len(w["w"]) == 2 for w in seg["words"][:-1])
    assert "".join(w["w"] for w in seg["words"]) == seg["text"].rstrip("。")
    assert all(seg["start"] <= w["start"] < w["end"] <= seg["end"] for w in seg["words"])


def test_run_asr_no_speech(work: Path) -> None:
    silent = mb.write_wav(work / "silent.wav", np.zeros((int(3 * mb.SR), 2), np.float32))
    with pytest.raises(StageError) as ei:
        run_asr(MockASR(), MockAligner(), str(silent), "auto")
    error, code = stage_error("asr", ei.value)
    assert (error["code"], code) == ("NO_SPEECH_DETECTED", 12)
    assert error["details"]["adapter_code"] == "NO_SPEECH_DETECTED"


def test_run_asr_language_not_supported_only_for_auto(vocals: Path) -> None:
    with pytest.raises(StageError) as ei:
        run_asr(MockASR(language="ja", language_prob=0.91), MockAligner(), str(vocals), "auto")
    error, code = stage_error("asr", ei.value)
    assert (error["code"], code) == ("LANGUAGE_NOT_SUPPORTED", 13)
    assert error["details"]["detected_lang"] == "ja" and error["details"]["detected_lang_prob"] == 0.91
    assert "chọn ngôn ngữ" in error["message"]
    # người dùng đã chọn ngôn ngữ thủ công: không kiểm ngôn ngữ nhận ra
    assert run_asr(MockASR(language="ja"), MockAligner(), str(vocals), "en")["language"] == "en"
    with pytest.raises(StageError) as ei2:
        run_asr(MockASR(), MockAligner(), str(vocals), "fr")
    assert ei2.value.code == "LANGUAGE_NOT_SUPPORTED"


def test_run_asr_no_speech_takes_precedence_over_language(work: Path) -> None:
    silent = mb.write_wav(work / "silent2.wav", np.zeros(int(2 * mb.SR), np.float32))
    with pytest.raises(StageError) as ei:
        run_asr(MockASR(language="nn"), None, str(silent), "auto")
    assert ei.value.code == "NO_SPEECH_DETECTED"


class _Recorder:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.audio_info: list[tuple[int, int]] = []


class _FakeASR(AdapterBase):
    def __init__(self, rec: _Recorder, segments: list[Segment], language: str = "en") -> None:
        self.rec, self.segments, self.language = rec, segments, language
        self.capabilities = Capabilities(languages=frozenset({"en", "zh"}), license="test")

    def load(self) -> None:
        self.rec.calls.append("asr.load")

    def unload(self) -> None:
        self.rec.calls.append("asr.unload")

    def transcribe(self, audio: Path, language: str | None, progress: Any) -> AsrResult:
        info = sf.info(str(audio))
        self.rec.audio_info.append((int(info.samplerate), int(info.channels)))
        self.rec.calls.append(f"asr.transcribe:{language}")
        progress(0.5, "nửa chừng")
        return AsrResult(segments=list(self.segments), language=self.language, language_prob=0.8)


class _FakeAligner(AdapterBase):
    def __init__(self, rec: _Recorder) -> None:
        self.rec = rec
        self.capabilities = Capabilities(languages=frozenset({"en", "zh"}), license="test")

    def load(self) -> None:
        self.rec.calls.append("align.load")

    def unload(self) -> None:
        self.rec.calls.append("align.unload")

    def align(self, audio: Path, segments: list[Segment], language: str, progress: Any) -> list[Segment]:
        info = sf.info(str(audio))
        self.rec.audio_info.append((int(info.samplerate), int(info.channels)))
        self.rec.calls.append(f"align.align:{language}")
        return segments


def test_run_asr_unloads_asr_before_loading_aligner_and_passes_16k_mono(vocals: Path) -> None:
    rec = _Recorder()
    asr = _FakeASR(rec, [Segment(id=1, start=0.5, end=2.5, text="hello there")])
    aligner = _FakeAligner(rec)
    run_asr(asr, aligner, str(vocals), "auto")
    assert rec.calls == ["asr.load", "asr.transcribe:None", "asr.unload", "align.load", "align.align:en",
                         "align.unload"]
    assert rec.audio_info == [(16_000, 1), (16_000, 1)]   # stems 44,1 kHz stereo đổi về 16 kHz mono


def test_run_asr_unloads_on_error(vocals: Path) -> None:
    rec = _Recorder()

    class Boom(_FakeASR):
        def transcribe(self, audio: Path, language: str | None, progress: Any) -> AsrResult:
            raise RuntimeError("hỏng")

    with pytest.raises(RuntimeError):
        run_asr(Boom(rec, []), _FakeAligner(rec), str(vocals), "en")
    assert rec.calls == ["asr.load", "asr.unload"]


def test_run_asr_cleans_messy_segments(vocals: Path) -> None:
    nan = float("nan")
    raw = [
        Segment(id=9, start=8.0, end=13.5, text="  past the end  ", asr_confidence=1.7,
                words=[Word("past", 8.0, 8.5), Word("the", nan, 9.0), Word("end", 9.0, 14.0),
                       Word("...", 9, 9.1)]),
        Segment(id=1, start=-0.3, end=1.0, text="before zero", asr_confidence=0.42,
                words=[Word("before", -0.3, 0.4), Word("zero", 0.4, 1.0)]),
        Segment(id=2, start=2.0, end=3.0, text="   ", asr_confidence=0.9),
        Segment(id=3, start=4.0, end=4.004, text="tiny", asr_confidence=0.9),
        Segment(id=4, start=5.0, end=6.0, text="？！", asr_confidence=0.9),
        Segment(id=5, start=nan, end=6.0, text="nan start"),
    ]
    out = run_asr(_FakeASR(_Recorder(), raw), None, str(vocals), "en")["segments"]
    assert [s["text"] for s in out] == ["before zero", "past the end"]
    first, last = out
    assert first["id"] == 1 and first["start"] == 0.0 and first["asr_confidence"] == 0.42
    assert first["words"][0] == {"w": "before", "start": 0.0, "end": 0.4}
    assert last["id"] == 2 and last["end"] == DUR and last["asr_confidence"] == 1.0
    assert [w["w"] for w in last["words"]] == ["past", "end"]
    assert last["words"][-1]["end"] == DUR


def test_uncovered_speech_pads_merges_and_drops_short() -> None:
    """Đoạn có tiếng không câu nào phủ (docs/adr/1013): câu nới 0,2 s mỗi bên, nối đoạn cách nhau <= 0,3 s,
    bỏ đoạn ngắn hơn 0,3 s, kẹp trong độ dài audio, làm tròn 10 ms."""
    from dubcore.audio.asr import uncovered_speech

    speech = [(0.5, 2.0), (3.0, 3.2), (5.0, 7.0), (7.2, 7.5), (11.8, 12.6), (9.0, float("nan"))]
    segs = [{"start": 1.0, "end": 1.8}, {"start": 5.5, "end": 6.0}]
    assert uncovered_speech(speech, segs, 12.0) == [
        {"start": 0.5, "end": 0.8},          # trước câu 1 (câu phủ từ 0,8)
        {"start": 5.0, "end": 5.3},          # trước câu 2
        {"start": 6.2, "end": 7.5},          # sau câu 2, nối với (7,2; 7,5); (3,0; 3,2) ngắn quá
    ]                                        # (11,8; 12,6) kẹp còn (11,8; 12,0): ngắn quá
    assert uncovered_speech(speech, segs, None)[-1] == {"start": 11.8, "end": 12.6}
    assert uncovered_speech(None, segs, 12.0) == [] and uncovered_speech([], [], 12.0) == []
    assert uncovered_speech([(1.0, 2.0)], [{"start": 1.0, "end": 2.0}], 12.0) == []


class _VadASR(_FakeASR):
    """ASR giả trả thêm vùng có tiếng theo VAD như WhisperAsrResult của faster_whisper."""

    def __init__(self, rec: _Recorder, segments: list[Segment], speech: list[tuple[float, float]]) -> None:
        super().__init__(rec, segments)
        self.speech = speech

    def transcribe(self, audio: Path, language: str | None, progress: Any) -> AsrResult:
        from dubcore.adapters.asr.faster_whisper import WhisperAsrResult

        res = super().transcribe(audio, language, progress)
        return WhisperAsrResult(segments=res.segments, language=res.language, language_prob=res.language_prob,
                                speech=list(self.speech))


def test_run_asr_reports_uncovered_speech_after_alignment(vocals: Path) -> None:
    """uncovered_speech tính trên câu cuối cùng (sau căn mốc và chia lại câu), không phải câu thô của ASR."""
    words = [Word("hello", 0.6, 1.0, 0.9), Word("there.", 1.1, 1.6, 0.9)]
    segs = [Segment(id=1, start=0.5, end=2.5, text="hello there.", words=words, asr_confidence=0.9)]
    speech = [(0.55, 1.7), (2.2, 2.6), (6.0, 7.0), (11.0, 11.1)]
    out = run_asr(_VadASR(_Recorder(), segs, speech), None, str(vocals), "en")
    assert [(s["start"], s["end"]) for s in out["segments"]] == [(0.5, 1.75)]   # bó vào từ, đệm 0,15 s
    # (2,2; 2,6) không còn câu nào phủ sau khi bó mốc; (11,0; 11,1) ngắn quá
    assert out["uncovered_speech"] == [{"start": 2.2, "end": 2.6}, {"start": 6.0, "end": 7.0}]
    plain = run_asr(_FakeASR(_Recorder(), segs), None, str(vocals), "en")
    assert plain["uncovered_speech"] == []      # adapter không có VAD


class _GapASR(_FakeASR):
    """ASR giả có bước lấp lỗ (docs/adr/1021): transcribe_gaps trả các câu của `found` nằm trong lỗ được
    đưa."""

    def __init__(self, rec: _Recorder, segments: list[Segment], found: list[Segment],
                 fill_gaps: bool = True) -> None:
        super().__init__(rec, segments)
        self.found, self.fill_gaps = found, fill_gaps
        self.gaps_seen: list[tuple[float, float]] = []

    def transcribe_gaps(self, audio: Path, gaps: list[tuple[float, float]], language: str,
                        segments: list[Segment], progress: Any = None) -> list[Segment]:
        info = sf.info(str(audio))
        self.rec.audio_info.append((int(info.samplerate), int(info.channels)))
        self.rec.calls.append(f"asr.gaps:{language}")
        self.gaps_seen = list(gaps)
        return [s for s in self.found if any(a - 0.3 <= s.start and s.end <= b + 0.3 for a, b in gaps)]


def test_run_asr_fills_gaps_inside_a_segment(vocals: Path) -> None:
    """Câu 0,5-6,5 s trải qua lời 3,5-6,5 s nhưng từ chỉ có ở hai đầu (chế độ theo lô đã cắt đoạn giữa): sau
    căn mốc, lỗ theo mốc từ + năng lượng được chép lại (nạp lại ASR, rồi căn mốc câu mới), câu cũ được tách
    quanh câu mới nên chia lại câu nối lời đúng thứ tự (docs/adr/1021)."""
    words = [Word("one", 0.6, 1.2, 0.9), Word("two", 1.3, 2.3, 0.9), Word("five", 5.6, 6.0, 0.9),
             Word("six.", 6.0, 6.4, 0.9)]
    seg1 = Segment(id=1, start=0.5, end=6.5, text="one two five six.", words=words, asr_confidence=0.9)
    seg2 = Segment(id=2, start=7.5, end=11.0, text="seven eight nine.", asr_confidence=0.9,
                   words=[Word("seven", 7.6, 8.8), Word("eight", 8.8, 9.9), Word("nine.", 9.9, 10.9)])
    found = [Segment(id=0, start=3.6, end=5.2, text="three four", asr_confidence=0.8,
                     words=[Word("three", 3.6, 4.3, 0.8), Word("four", 4.3, 5.2, 0.8)])]
    rec = _Recorder()
    asr = _GapASR(rec, [seg1, seg2], found)
    out = run_asr(asr, _FakeAligner(rec), str(vocals), "en")
    assert [s["text"] for s in out["segments"]] == ["one two three four five six.", "seven eight nine."]
    assert [w["w"] for w in out["segments"][0]["words"]] == ["one", "two", "three", "four", "five", "six."]
    assert len(asr.gaps_seen) == 1
    a, b = asr.gaps_seen[0]
    assert 3.3 <= a <= 3.7 and 5.2 <= b <= 5.6          # lời 3,5-6,5 s trừ từ "five" (nới 0,2 s)
    assert rec.calls == ["asr.load", "asr.transcribe:en", "asr.unload", "align.load", "align.align:en",
                         "align.unload", "asr.load", "asr.gaps:en", "asr.unload", "align.load",
                         "align.align:en", "align.unload"]
    assert set(rec.audio_info) == {(16_000, 1)}
    # tắt fill_gaps: không nghe lại, lời giữa câu vẫn sót
    rec2 = _Recorder()
    off = run_asr(_GapASR(rec2, [seg1, seg2], found, fill_gaps=False), _FakeAligner(rec2), str(vocals), "en")
    assert "asr.gaps:en" not in rec2.calls and "three" not in " ".join(s["text"] for s in off["segments"])
    # không còn lỗ: không nạp lại model
    full = [Segment(id=1, start=0.5, end=2.5, text="a.", words=[Word("a.", 0.5, 2.5)]),
            Segment(id=2, start=3.5, end=6.5, text="b.", words=[Word("b.", 3.5, 6.5)]),
            Segment(id=3, start=7.5, end=11.0, text="c.", words=[Word("c.", 7.5, 11.0)])]
    rec3 = _Recorder()
    run_asr(_GapASR(rec3, full, found), _FakeAligner(rec3), str(vocals), "en")
    assert rec3.calls.count("asr.load") == 1


def test_run_asr_voice_timing_extends_squeezed_words(vocals: Path) -> None:
    """voice_timing (ADR 1021): chữ cuối câu bị căn mốc ép còn 20 ms trong khi giọng còn tới 2,5 s; sau căn
    mốc, mốc từ được kéo theo năng lượng vocals nên câu (và cửa sổ nói của các khâu sau) không ngắn hơn lời
    thật."""
    words = [Word("hello", 0.5, 1.0, 0.9), Word("there.", 1.2, 1.22, 0.9)]
    segs = [Segment(id=1, start=0.5, end=1.3, text="hello there.", words=words, asr_confidence=0.9)]
    rec = _Recorder()
    plain = run_asr(_FakeASR(rec, segs), _FakeAligner(rec), str(vocals), "en")
    assert plain["segments"][0]["words"][-1]["end"] == 1.22
    snapped = run_asr(_FakeASR(_Recorder(), segs), _FakeAligner(_Recorder()), str(vocals), "en",
                      voice_timing={"enabled": True, "rel_db": -18, "tail": 2.0})
    last = snapped["segments"][0]["words"][-1]
    assert 2.3 <= last["end"] <= 2.6                     # câu 1 của file mẫu có tiếng 0,5-2,5 s
    assert snapped["segments"][0]["end"] >= last["end"]
    off = run_asr(_FakeASR(_Recorder(), segs), None, str(vocals), "en", voice_timing={"enabled": False})
    assert off["segments"][0]["words"][-1]["end"] == 1.22


def test_voice_timing_params() -> None:
    assert asr_stage.voice_timing_params(None) is None
    assert asr_stage.voice_timing_params({"enabled": False, "rel_db": -18}) is None
    assert asr_stage.voice_timing_params({"enabled": True, "rel_db": -18, "tail": 1}) == {"rel_db": -18.0,
                                                                                         "tail": 1.0}
    for bad in ({"rel_db": "x"}, {"unknown": 1.0}):
        with pytest.raises(StageError):
            asr_stage.voice_timing_params(bad)


def test_run_asr_nullable_confidence(vocals: Path) -> None:
    out = run_asr(_FakeASR(_Recorder(), [Segment(1, 1.0, 2.0, "x", asr_confidence=None)]), None, str(vocals))
    assert out["segments"][0]["asr_confidence"] is None and out["segments"][0]["words"] == []
    assert asr_stage.job_segment(out["segments"][0])["flags"] == {"low_confidence": False}


# ---- khâu ----


def _job(work: Path, name: str, vocals_src: Path, **fields: Any) -> Path:
    job_dir = mb.new_job(work / name, **fields)
    (job_dir / "stems").mkdir(exist_ok=True)
    (job_dir / jobfile.VOCALS).write_bytes(vocals_src.read_bytes())
    job = jobfile.load(job_dir)
    job.update(vocals=jobfile.VOCALS, background=jobfile.BACKGROUND, duration=DUR)
    jobfile.save(job_dir, job)
    return job_dir


def _run(job_dir: Path, pipeline_cfg: dict[str, Any]) -> None:
    asr_stage.run(job_dir, mb.build_stage_cfg(pipeline_cfg, "asr", job_dir), MemoryChannel("asr"))


def test_asr_stage_writes_job_json(work: Path, vocals: Path, pipeline_cfg: dict[str, Any]) -> None:
    job_dir = _job(work, "stage", vocals)
    _run(job_dir, pipeline_cfg)
    job = jobfile.load(job_dir, validate=True)
    assert (job["source_lang"], job["detected_lang"], job["detected_lang_prob"]) == ("en", "en", 0.99)
    segs = job["segments"]
    assert len(segs) == 3 and all("speaker" not in s and "vi" not in s for s in segs)
    assert [s["flags"]["low_confidence"] for s in segs] == [False, False, True]
    assert all(set(s) >= {"id", "start", "end", "text", "words", "asr_confidence", "flags"} for s in segs)
    assert job["uncovered_speech"] == []       # adapter mock không có VAD (docs/adr/1013)


def test_asr_stage_explicit_language_and_rerun_replaces_segments(work: Path, vocals: Path,
                                                                  pipeline_cfg: dict[str, Any]) -> None:
    job_dir = _job(work, "zh", vocals, options={"source_lang": "zh"},
                   segments=[{"id": 1, "start": 0.0, "end": 1.0, "text": "cũ", "speaker": "SPK_0",
                              "vi": "x"}],
                   detected_lang="ja", detected_lang_prob=0.9)
    _run(job_dir, pipeline_cfg)
    job = jobfile.load(job_dir, validate=True)
    assert job["source_lang"] == "zh" and job["detected_lang"] is None and job["detected_lang_prob"] is None
    assert all("vi" not in s and s["text"].endswith("。") for s in job["segments"])
    first = jobfile.load(job_dir)["segments"]
    _run(job_dir, pipeline_cfg)
    assert jobfile.load(job_dir)["segments"] == first   # chạy lại cho cùng kết quả


def test_asr_stage_writes_uncovered_speech(work: Path, vocals: Path, pipeline_cfg: dict[str, Any],
                                           monkeypatch: pytest.MonkeyPatch) -> None:
    """job.json có uncovered_speech [{start, end}] hợp schema; chạy lại asr thì thay (docs/adr/1013)."""
    from dubcore.core.interfaces import Stage

    words = [Word("hello", 0.6, 1.0, 0.9), Word("there.", 1.1, 1.8, 0.9)]
    segs = [Segment(id=1, start=0.5, end=2.0, text="hello there.", words=words, asr_confidence=0.9)]
    speech = [(0.6, 1.8), (4.0, 5.0)]
    real = registry.create_from_config

    def create(stage: Any, cfg: Any) -> Any:
        if Stage(stage) is Stage.ASR:
            return _VadASR(_Recorder(), segs, speech)
        return real(stage, cfg)

    monkeypatch.setattr(registry, "create_from_config", create)
    job_dir = _job(work, "uncovered", vocals)
    _run(job_dir, pipeline_cfg)
    job = jobfile.load(job_dir, validate=True)
    assert job["uncovered_speech"] == [{"start": 4.0, "end": 5.0}]
    speech[1] = (4.0, 4.1)                    # chạy lại: thay, không cộng dồn
    _run(job_dir, pipeline_cfg)
    assert jobfile.load(job_dir)["uncovered_speech"] == []


def test_asr_stage_errors_leave_job_untouched(work: Path, pipeline_cfg: dict[str, Any]) -> None:
    silent = mb.write_wav(work / "silent_stage.wav", np.zeros((int(2 * mb.SR), 2), np.float32))
    job_dir = _job(work, "nospeech", silent)
    before = (job_dir / "job.json").read_bytes()
    with pytest.raises(StageError) as ei:
        _run(job_dir, pipeline_cfg)
    assert ei.value.code == "NO_SPEECH_DETECTED"
    assert (job_dir / "job.json").read_bytes() == before
    missing = mb.new_job(work / "novocals")
    with pytest.raises(StageError) as ei2:
        _run(missing, pipeline_cfg)
    assert ei2.value.code == "STAGE_FAILED"


# ---- adapter mock ----


def test_mock_asr_and_aligner_contract(vocals: Path) -> None:
    for stage, cls, proto in (("asr", MockASR, ASR), ("align", MockAligner, Aligner)):
        spec = registry.get_spec(stage, "mock")
        assert spec.venv == "core" and spec.cls is cls
        adapter = registry.create(stage, "mock", {})
        assert isinstance(adapter, proto) and adapter.capabilities.languages == frozenset({"en", "zh"})
    with pytest.raises(AdapterError) as ei:
        MockASR().transcribe(vocals, None, lambda f, m: None)
    assert ei.value.code == "MODEL_NOT_LOADED"
    with MockASR() as m, pytest.raises(AdapterError) as ei2:
        m.transcribe(vocals, "fr", lambda f, m: None)
    assert ei2.value.code == "LANGUAGE_NOT_SUPPORTED"
    with pytest.raises(AdapterError):
        registry.create("asr", "mock", {"language_prob": 2.0})


def test_placeholder_text_is_deterministic() -> None:
    assert placeholder_text(3, 2.0, "en") == placeholder_text(3, 2.0, "en")
    assert len(placeholder_text(1, 2.0, "en").split()) == 5
    zh = placeholder_text(2, 2.0, "zh")
    assert zh.endswith("。") and len(zh) == 9
    assert placeholder_text(1, 2.0, "en") != placeholder_text(2, 2.0, "en")


def test_even_words() -> None:
    seg = Segment(id=1, start=1.0, end=3.0, text="Hello there, my friend.")
    ws = even_words(seg, "en")
    assert [w.text for w in ws] == ["Hello", "there,", "my", "friend."]
    assert [round(w.start, 3) for w in ws] == [1.0, 1.5, 2.0, 2.5] and math.isclose(ws[-1].end, 3.0)
    assert even_words(Segment(id=1, start=0, end=1, text="。"), "zh") == []



def _seg(start: float, end: float, words: list[tuple[str, float | None, float | None]], text: str = "",
         conf: float | None = 0.9) -> Segment:
    return Segment(id=0, start=start, end=end, text=text or " ".join(w for w, _, _ in words),
                   words=[Word(w, ws, we) for w, ws, we in words], asr_confidence=conf)  # type: ignore[arg-type]


def test_resegment_tightens_to_words() -> None:
    """Whisper trả câu trùm cả đoạn nhạc ("He won." dài 55 giây): mốc câu bó vào từ, chừa EDGE_PAD."""
    out = asr_stage._resegment([_seg(976.45, 1031.76, [("He", 1010.14, 1010.24), ("won.", 1019.6, 1020.3)])],
                               "en")
    assert [(s.text, round(s.start, 2), round(s.end, 2)) for s in out] == [("He won.", 1009.99, 1020.45)]


def test_resegment_splits_at_sentence_end_across_whisper_segments() -> None:
    """Câu Whisper cắt giữa câu nói: "If only" ở câu trước, "father could see me now." ở câu sau."""
    a = _seg(586.2, 597.4, [("endure?", 586.3, 586.9), ("Fight", 590.0, 590.3), ("is", 590.4, 590.5),
                            ("you.", 590.6, 591.0), ("If", 596.8, 597.0), ("only", 597.1, 597.4)])
    b = _seg(600.0, 608.4, [("father", 600.1, 600.6), ("could", 606.1, 606.5), ("see", 606.6, 606.9),
                            ("me", 607.0, 607.3), ("now.", 607.5, 608.2)])
    out = asr_stage._resegment([a, b], "en")
    assert [s.text for s in out] == ["endure?", "Fight is you.", "If only father could see me now."]
    assert all(x.end <= y.start for x, y in zip(out, out[1:]))
    assert out[2].start == pytest.approx(596.8 - asr_stage.EDGE_PAD)


def test_resegment_pause_after_comma_or_unpunctuated() -> None:
    comma = _seg(0.0, 6.0, [("Wait,", 0.0, 0.4), ("listen", 3.0, 3.4), ("now.", 3.5, 3.9)])
    assert [s.text for s in asr_stage._resegment([comma], "en")] == ["Wait,", "listen now."]
    mid = _seg(0.0, 6.0, [("Wait", 0.0, 0.4), ("listen", 3.0, 3.4), ("now.", 3.5, 3.9)])
    # Lời có dấu câu mà lặng không sau dấu phẩy: giữa câu, không cắt.
    assert [s.text for s in asr_stage._resegment([mid], "en")] == ["Wait listen now."]
    bare = _seg(0.0, 9.0, [("thanked", 0.0, 0.4), ("you", 0.5, 0.7), ("next", 4.0, 4.4), ("up", 4.5, 4.8)])
    assert [s.text for s in asr_stage._resegment([bare], "en")] == ["thanked you", "next up"]
    # Phần chưa có dấu câu nối với câu có dấu: lặng rồi từ viết hoa thì là câu mới.
    mixed = _seg(0.0, 9.0, [("and", 0.0, 0.3), ("we're", 0.4, 0.8), ("Get", 3.0, 3.3), ("it", 3.4, 3.5),
                            ("started.", 3.6, 4.0)])
    assert [s.text for s in asr_stage._resegment([mixed], "en")] == ["and we're", "Get it started."]
    lower = _seg(0.0, 9.0, [("If", 0.0, 0.2), ("only", 0.3, 0.6), ("father", 3.6, 4.0), ("knew.", 4.1, 4.5)])
    assert [s.text for s in asr_stage._resegment([lower], "en")] == ["If only father knew."]


def test_resegment_keeps_untimed_words_and_original_text() -> None:
    """Từ không có mốc (số WhisperX không căn được) vẫn ở trong câu; câu không đổi giữ nguyên lời gốc."""
    seg = _seg(1.0, 4.0, [("It's", 1.0, 1.2), ("2024", None, None), ("now.", 1.6, 2.0)], "It's 2024 now.")
    out = asr_stage._resegment([seg], "en")
    assert [s.text for s in out] == ["It's 2024 now."] and len(out[0].words) == 3
    no_words = Segment(id=0, start=5.0, end=6.0, text="xin chào", words=[])
    assert asr_stage._resegment([no_words], "en")[0].text == "xin chào"


def test_resegment_max_duration_cuts_at_largest_pause_and_abbreviation() -> None:
    words = [(f"w{i}", float(i), i + 0.9) for i in range(25)]   # 25 giây không dấu câu, lặng 0,1 giây
    words[12] = ("w12", 12.5, 13.0)                               # lặng lớn nhất trước w12 (0,6 giây)
    out = asr_stage._resegment([_seg(0.0, 25.0, words)], "en")
    assert [s.words[0].text for s in out] == ["w0", "w12"]
    assert all(s.end - s.start <= asr_stage.MAX_SEG + 2 * asr_stage.EDGE_PAD for s in out)
    mr = _seg(0.0, 3.0, [("Mr.", 0.0, 0.3), ("Smith", 0.4, 0.8), ("left.", 0.9, 1.3)])
    assert [s.text for s in asr_stage._resegment([mr], "en")] == ["Mr. Smith left."]


def test_resegment_chinese_uses_punctuation_from_text() -> None:
    words = [("你", 0.0, 0.2), ("好", 0.2, 0.4), ("再", 0.6, 0.8), ("见", 0.8, 1.0)]
    out = asr_stage._resegment([_seg(0.0, 1.0, words, "你好。再见。")], "zh")
    assert [s.text for s in out] == ["你好。", "再见。"]
