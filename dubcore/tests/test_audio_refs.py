"""extract_ref_samples: chọn đoạn mẫu giọng, cắt ghép bằng ffmpeg, ref_text và đoán giới tính."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterator

import media_builder as mb
import numpy as np
import pytest
import soundfile as sf

from dubcore.audio import extract_ref_samples
from dubcore.audio.refs import Span, estimate_f0, guess_gender, ref_text_for, select_spans
from dubcore.audio.vad import hop_energies, to_db

pytestmark = pytest.mark.skipif(not mb.HAVE_FFMPEG, reason="cần ffmpeg và ffprobe")

DUR = 30.0


@pytest.fixture(scope="module")
def work(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    yield from mb.fast_tmpdir(tmp_path_factory.mktemp("refs"))


def _seg(sid: int, start: float, end: float, speaker: str, text: str | None = None, conf: float = 0.9,
         n_words: int | None = None) -> dict[str, Any]:
    """Câu có words chia đều (mỗi từ 0,5 s nếu không chỉ định số từ)."""
    n = n_words or max(1, int(round((end - start) / 0.5)))
    step = (end - start) / n
    words = [{"w": f"w{sid}_{k}", "start": round(start + k * step, 2),
              "end": round(start + (k + 1) * step, 2)} for k in range(n)]
    return {"id": sid, "start": start, "end": end, "speaker": speaker, "asr_confidence": conf,
            "text": text if text is not None else " ".join(w["w"] for w in words) + ".", "words": words}


@pytest.fixture(scope="module")
def vocals(work: Path) -> Path:
    lines = [mb.Line(0.0, 2.0, 120), mb.Line(3.0, 6.0, 120), mb.Line(10.0, 1.0, 120),
             mb.Line(12.0, 14.0, 230), mb.Line(27.0, 2.5, 230)]
    return mb.write_wav(work / "vocals.wav", mb.dialogue(lines, DUR, music_amp=None))


def _db(path: Path) -> tuple[np.ndarray, float]:
    e, hop = hop_energies(path)
    return to_db(e), hop


def test_single_long_segment_is_enough(vocals: Path) -> None:
    segs = [_seg(1, 0.0, 2.0, "SPK_0"), _seg(2, 3.0, 9.0, "SPK_0"), _seg(3, 10.0, 11.0, "SPK_0")]
    db, hop = _db(vocals)
    assert select_spans("SPK_0", segs, db, hop, 5.0, 10.0) == [Span(3.0, 9.0)]


def test_merges_segments_until_min_len_in_time_order(vocals: Path) -> None:
    segs = [_seg(1, 0.0, 2.0, "SPK_0"), _seg(2, 3.0, 6.0, "SPK_0"), _seg(3, 10.0, 11.0, "SPK_0")]
    db, hop = _db(vocals)
    spans = select_spans("SPK_0", segs, db, hop, 5.0, 10.0)
    assert spans == [Span(0.0, 2.0), Span(3.0, 6.0)]   # 3 s rồi 2 s, xếp theo thời gian
    assert sum(s.duration for s in spans) == pytest.approx(5.0)


def test_truncates_long_segment_at_word_boundary(vocals: Path) -> None:
    segs = [_seg(1, 12.0, 26.0, "SPK_1", n_words=10)]   # mỗi từ 1,4 s
    db, hop = _db(vocals)
    spans = select_spans("SPK_1", segs, db, hop, 5.0, 10.0)
    assert len(spans) == 1 and spans[0].start == 12.0
    assert spans[0].end == pytest.approx(12.0 + 7 * 1.4)   # từ thứ 7 kết thúc ở 21,8 s (<= 22 s)
    assert spans[0].duration <= 10.0


def test_excludes_overlap_with_other_speakers(vocals: Path) -> None:
    segs = [_seg(1, 3.0, 9.0, "SPK_0", n_words=12), _seg(2, 5.0, 6.5, "SPK_1"), _seg(3, 0.0, 2.0, "SPK_0")]
    db, hop = _db(vocals)
    spans = select_spans("SPK_0", segs, db, hop, 5.0, 10.0)
    for sp in spans:
        assert sp.end <= 5.0 + 1e-9 or sp.start >= 6.5 - 1e-9     # không chạm lời của SPK_1
    assert sum(s.duration for s in spans) >= 4.5


def test_speaker_fully_overlapped_still_gets_own_lines(vocals: Path) -> None:
    segs = [_seg(1, 3.0, 9.0, "SPK_0"), _seg(2, 4.0, 6.0, "SPK_1")]
    db, hop = _db(vocals)
    spans = select_spans("SPK_1", segs, db, hop, 5.0, 10.0)
    assert spans == [Span(4.0, 6.0)]


def test_prefers_confident_segments(vocals: Path) -> None:
    segs = [_seg(1, 12.0, 20.0, "SPK_1", conf=0.4), _seg(2, 27.0, 29.5, "SPK_1", conf=0.95)]
    db, hop = _db(vocals)
    spans = select_spans("SPK_1", segs, db, hop, 2.0, 10.0, min_confidence=0.7)
    assert spans == [Span(27.0, 29.5)]
    spans_any = select_spans("SPK_1", segs, db, hop, 2.0, 10.0, min_confidence=0.0)
    assert spans_any == [Span(12.0, 20.0)]   # không lọc thì câu dài hơn thắng


def test_ref_text_whole_and_partial_segments() -> None:
    text = "Hello there, my friend. How are you?"
    seg = {"id": 1, "start": 0.0, "end": 3.5, "speaker": "SPK_0", "text": text,
           "words": [{"w": w, "start": i * 0.5, "end": (i + 1) * 0.5}
                     for i, w in enumerate(["Hello", "there,", "my", "friend.", "How", "are", "you?"])]}
    assert ref_text_for("SPK_0", [Span(0.0, 3.5)], [seg]) == text
    assert ref_text_for("SPK_0", [Span(0.0, 2.0)], [seg]) == "Hello there, my friend."
    assert ref_text_for("SPK_0", [Span(2.0, 3.5)], [seg]) == "How are you?"
    zh_words = ["你", "怎么", "现在", "才", "来"]
    zh = [{"id": 2, "start": 0.0, "end": 2.0, "speaker": "SPK_1", "text": "你怎么现在才来？",
           "words": [{"w": c, "start": i * 0.4, "end": (i + 1) * 0.4} for i, c in enumerate(zh_words)]},
          {"id": 3, "start": 3.0, "end": 5.0, "speaker": "SPK_1", "text": "我在这儿等了你。", "words": []}]
    assert ref_text_for("SPK_1", [Span(0.0, 2.0), Span(3.0, 5.0)], zh) == "你怎么现在才来？我在这儿等了你。"


def test_extract_ref_samples_auto(work: Path, vocals: Path) -> None:
    segs = [_seg(1, 0.0, 2.0, "SPK_0"), _seg(2, 3.0, 9.0, "SPK_0"), _seg(3, 12.0, 26.0, "SPK_1", n_words=28),
            _seg(4, 27.0, 29.5, "SPK_1")]
    seen: list[float] = []
    out = extract_ref_samples(str(vocals), segs, str(work / "auto" / "refs"),
                              progress=lambda f, m: seen.append(f))
    assert set(out) == {"SPK_0", "SPK_1"} and seen[-1] == 1.0
    a, b = out["SPK_0"], out["SPK_1"]
    assert a["ref_audio"] == "refs/SPK_0.wav" and a["spans"] == [{"start": 3.0, "end": 9.0}]
    assert a["duration"] == 6.0 and a["ref_text"] == segs[1]["text"] and a["gender"] == "male"
    assert b["spans"][0]["start"] == 12.0 and 5.0 <= b["duration"] <= 10.0 and b["gender"] == "female"
    for item in out.values():
        info = sf.info(str(work / "auto" / item["ref_audio"]))
        assert (info.samplerate, info.channels, info.subtype) == (24_000, 1, "PCM_16")
        assert abs(info.duration - item["duration"]) <= 0.01
    assert not list((work / "auto" / "refs").glob("*.part"))


def test_extract_ref_samples_given_spans(work: Path, vocals: Path) -> None:
    segs = [_seg(1, 3.0, 9.0, "SPK_0"), _seg(2, 12.0, 26.0, "SPK_1")]
    spans = {"SPK_1": [{"start": 20.0, "end": 22.0}, {"start": 12.5, "end": 14.0},
                       {"start": 13.5, "end": 15.0}, {"start": 29.0, "end": 40.0}]}
    out = extract_ref_samples(str(vocals), segs, str(work / "given"), spans=spans)
    assert list(out) == ["SPK_1"]
    item = out["SPK_1"]
    assert item["ref_audio"] == "given/SPK_1.wav"
    assert item["spans"] == [{"start": 12.5, "end": 15.0}, {"start": 20.0, "end": 22.0},
                             {"start": 29.0, "end": 30.0}]   # gộp đoạn chồng, kẹp vào độ dài audio
    assert item["duration"] == 5.5
    assert abs(sf.info(str(work / "given" / "SPK_1.wav")).duration - 5.5) <= 0.01
    words = item["ref_text"].split()
    assert words[0] == "w2_1" and "w2_16" in words   # chỉ các từ nằm trọn trong đoạn
    with pytest.raises(ValueError):
        extract_ref_samples(str(vocals), segs, str(work / "given"),
                            spans={"SPK_0": [{"start": 50, "end": 60}]})


def test_cut_preserves_audio_content(work: Path) -> None:
    sr = mb.SR
    x = np.zeros(int(4 * sr), np.float32)
    x[int(1.0 * sr):int(2.0 * sr)] = mb.speech_like(1.0, sr, 200.0, 0.5)
    src = mb.write_wav(work / "cut_src.wav", np.stack([x, x], 1))
    out = extract_ref_samples(str(src), [], str(work / "cut"), spans={"SPK_0": [{"start": 0.9, "end": 2.1}]})
    y, ysr = sf.read(str(work / out["SPK_0"]["ref_audio"]), dtype="float32")
    assert ysr == 24_000 and abs(len(y) / ysr - 1.2) < 0.002
    on = np.flatnonzero(np.abs(y) > 0.05)
    assert on[0] / ysr == pytest.approx(0.1, abs=0.01) and on[-1] / ysr == pytest.approx(1.1, abs=0.01)


def test_f0_and_gender(work: Path) -> None:
    sr = 24_000
    for f0 in (110.0, 140.0, 220.0, 260.0):
        assert estimate_f0(mb.speech_like(2.0, sr, f0, 0.3), sr) == pytest.approx(f0, rel=0.03)
    assert guess_gender(mb.write_wav(work / "m.wav", mb.speech_like(2.0, sr, 120.0), sr)) == "male"
    assert guess_gender(mb.write_wav(work / "f.wav", mb.speech_like(2.0, sr, 230.0), sr)) == "female"
    assert guess_gender(mb.write_wav(work / "mid.wav", mb.speech_like(2.0, sr, 165.0), sr)) is None
    noise = np.random.default_rng(0).standard_normal(2 * sr).astype(np.float32) * 0.1
    assert guess_gender(mb.write_wav(work / "n.wav", noise, sr)) is None
    assert guess_gender(mb.write_wav(work / "z.wav", np.zeros(sr, np.float32), sr)) is None
    assert estimate_f0(np.zeros(10, np.float32), sr) is None


def test_invalid_lengths(vocals: Path, work: Path) -> None:
    with pytest.raises(ValueError):
        extract_ref_samples(str(vocals), [], str(work / "bad"), min_len=5, max_len=0)
    assert extract_ref_samples(str(vocals), [], str(work / "empty")) == {}


def test_api_style_ids_are_normalized(work: Path, vocals: Path) -> None:
    """API truyền id nhân vật "spk_1" và câu lấy từ CSDL: file vẫn là refs/SPK_1.wav, ref_text vẫn đúng."""
    segs = [dict(_seg(1, 12.0, 14.0, "SPK_1"), speaker="spk_1")]
    out = extract_ref_samples(str(vocals), segs, str(work / "api" / "refs"),
                              spans={"spk_1": [{"start": 12.0, "end": 14.0}]})
    assert list(out) == ["SPK_1"] and out["SPK_1"]["ref_audio"] == "refs/SPK_1.wav"
    assert out["SPK_1"]["ref_text"] == segs[0]["text"]
    assert (work / "api" / "refs" / "SPK_1.wav").is_file()
