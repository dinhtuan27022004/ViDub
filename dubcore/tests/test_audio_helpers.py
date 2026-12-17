"""Tiện ích của khâu âm thanh: VAD theo năng lượng, tách và định vị từ, ffprobe, ffmpeg có tiến độ."""

from __future__ import annotations

import sys
import types
from pathlib import Path

import media_builder as mb
import numpy as np
import pytest
import soundfile as sf

from dubcore.audio import fftools, probe, vad, words
from dubcore.core.interfaces import AdapterError

# ---- VAD ----


def _bursts(path: Path, sr: int, spans: list[tuple[float, float]], total: float, amp: float = 0.3) -> Path:
    x = np.zeros(int(total * sr), np.float32)
    for a, b in spans:
        seg = mb.speech_like(b - a, sr, 150.0, amp, seed=int(a * 10))
        x[int(a * sr):int(a * sr) + len(seg)] = seg
    return mb.write_wav(path, x, sr)


@pytest.mark.parametrize("sr", [16_000, 22_050, 44_100])
def test_hop_energies_streaming_matches_in_memory(tmp_path: Path, sr: int) -> None:
    p = _bursts(tmp_path / "a.wav", sr, [(0.5, 1.5)], 2.0)
    energies, hop = vad.hop_energies(p, block_hops=7)   # khối nhỏ để thử ghép phần dư giữa các khối
    x, _ = sf.read(str(p), dtype="float64")
    h = int(round(sr * vad.HOP_S))
    n = len(x) // h
    expect = np.mean(np.square(x[:n * h].reshape(n, h)), axis=1)
    assert hop == pytest.approx(h / sr)
    assert np.allclose(energies[:n], expect, rtol=1e-5, atol=1e-12)
    assert len(energies) == n + (1 if len(x) % h else 0)


def test_energy_regions_finds_bursts_and_merges_short_gaps(tmp_path: Path) -> None:
    p = _bursts(tmp_path / "b.wav", 16_000, [(0.5, 1.5), (1.65, 2.5), (4.0, 5.0)], 6.0)
    regions = vad.file_regions(p, min_gap_s=0.35)
    assert len(regions) == 2   # khoảng lặng 0,15 s được lấp
    assert regions[0].start == pytest.approx(0.5, abs=0.04) and regions[0].end == pytest.approx(2.5, abs=0.04)
    assert regions[1].start == pytest.approx(4.0, abs=0.04) and regions[1].end == pytest.approx(5.0, abs=0.04)
    assert all(r.level_db < 0 for r in regions)


def test_energy_regions_drops_short_blips_and_silence(tmp_path: Path) -> None:
    p = _bursts(tmp_path / "c.wav", 16_000, [(1.0, 1.1), (2.0, 3.0)], 4.0)
    regions = vad.file_regions(p, min_speech_s=0.3)
    assert [round(r.start, 1) for r in regions] == [2.0]
    silent = mb.write_wav(tmp_path / "s.wav", np.zeros(16_000, np.float32), 16_000)
    assert vad.file_regions(silent) == []
    quiet = mb.write_wav(tmp_path / "q.wav", mb.speech_like(1.0, 16_000, amp=0.001), 16_000)
    assert vad.file_regions(quiet, floor_db=-45.0) == []   # dưới ngưỡng tuyệt đối


def test_energy_regions_splits_long_regions(tmp_path: Path) -> None:
    p = _bursts(tmp_path / "d.wav", 16_000, [(0.0, 9.0)], 9.5)
    regions = vad.file_regions(p, max_region_s=4.0)
    assert len(regions) >= 3
    assert all(r.duration <= 4.0 + 1e-6 for r in regions)
    assert regions[0].start == pytest.approx(0.0, abs=0.03)
    for a, b in zip(regions, regions[1:]):
        assert a.end == pytest.approx(b.start)


def test_energy_regions_empty_input() -> None:
    assert vad.energy_regions(np.zeros(0), 0.01) == []
    assert vad.energy_regions(np.ones(10), 0.0) == []


# ---- từ và văn bản ----


def test_split_words_en_and_zh() -> None:
    assert words.split_words("Hello, there -- my friend!", "en") == ["Hello,", "there", "my", "friend!"]
    assert words.split_words("你怎么现在才来？OK吧", "zh") == [
        "你", "怎", "么", "现", "在", "才", "来", "OK", "吧"]
    assert words.split_words("我们 meet 3点", None) == ["我", "们", "meet", "3", "点"]
    assert words.split_words("", "en") == []


def test_is_punct_and_cjk() -> None:
    assert words.is_punct_token("？") and words.is_punct_token("...") and words.is_punct_token("  ")
    assert not words.is_punct_token("a.") and not words.is_punct_token("你")
    assert words.has_cjk("abc你") and not words.has_cjk("Sao giờ anh mới tới?")


def test_locate_words_and_text_slices_keep_punctuation() -> None:
    text = "Hello there, my friend. How are you?"
    toks = ["Hello", "there,", "my", "friend.", "How", "are", "you?"]
    locs = words.locate_words(text, toks)
    assert all(loc is not None for loc in locs)
    assert words.text_for_words(text, toks, 0, 3, from_start=True) == "Hello there, my friend."
    assert words.text_for_words(text, toks, 4, 6, to_end=True) == "How are you?"
    assert words.text_for_words(text, toks, 2, 3) == "my friend."
    zh = "你怎么现在才来？我在这儿等你。"
    zt = ["你", "怎么", "现在", "才", "来", "我", "在", "这儿", "等", "你"]
    assert words.text_for_words(zh, zt, 0, 4, from_start=True) == "你怎么现在才来？"
    assert words.text_for_words(zh, zt, 5, 9, to_end=True) == "我在这儿等你。"
    # từ không có trong câu: ghép lại các từ
    assert words.text_for_words("abc", ["x", "y"], 0, 1) == "x y"


def test_join_tokens() -> None:
    assert words.join_tokens(["Xin", " chào "]) == "Xin chào"
    assert words.join_tokens(["你怎么", "来？"]) == "你怎么来？"


def _chars(text: str, start: float = 0.0, step: float = 0.2) -> list[dict[str, float | str]]:
    return [{"w": ch, "start": round(start + i * step, 2), "end": round(start + (i + 1) * step, 2)}
            for i, ch in enumerate(c for c in text if words.is_cjk_char(c))]


def test_group_zh_words_with_segmenter() -> None:
    items = _chars("你怎么现在才来")
    grouped = words.group_zh_words(items, "你怎么现在才来？",
                                   cut=lambda s: ["你", "怎么", "现在", "才", "来", "？"])
    assert [w["w"] for w in grouped] == ["你", "怎么", "现在", "才", "来"]
    assert grouped[1]["start"] == items[1]["start"] and grouped[1]["end"] == items[2]["end"]


def test_group_zh_words_falls_back_to_chars() -> None:
    items = _chars("你怎么")
    assert words.group_zh_words(items, "你怎么", cut=lambda s: ["完全", "不同"]) == items   # lệch: giữ ký tự
    already = [{"w": "怎么", "start": 0.0, "end": 0.4}]
    assert words.group_zh_words(already, "怎么", cut=lambda s: ["怎么"]) == already


def test_group_zh_words_uses_jieba_when_installed(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = types.ModuleType("jieba")
    fake.lcut = lambda s: ["我们", "走", "吧"]  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "jieba", fake)
    grouped = words.group_zh_words(_chars("我们走吧"), "我们走吧")
    assert [w["w"] for w in grouped] == ["我们", "走", "吧"]


# ---- ffprobe ----


def test_parse_duration_variants() -> None:
    assert probe.parse_duration("312.480000") == pytest.approx(312.48)
    assert probe.parse_duration("00:05:12.480000000") == pytest.approx(312.48)
    for bad in (None, "", "N/A", "abc", "-1", "nan"):
        assert probe.parse_duration(bad) is None


def test_media_info_ignores_cover_art_and_reads_mkv_tags() -> None:
    data = {
        "format": {"duration": "10.5"},
        "streams": [
            {"codec_type": "audio", "codec_name": "aac", "channels": 2, "sample_rate": "44100",
             "tags": {"DURATION": "00:00:10.500000000"}},
            {"codec_type": "video", "codec_name": "mjpeg", "disposition": {"attached_pic": 1}},
        ],
    }
    info = probe.media_info_from_probe(data)
    assert info.has_audio and not info.has_video
    assert info.audio_duration == pytest.approx(10.5) and info.duration == pytest.approx(10.5)
    assert info.audio_channels == 2 and info.audio_sample_rate == 44_100
    no_format = probe.media_info_from_probe({"streams": [{"codec_type": "video", "duration": "4.0",
                                                         "width": 320, "height": 240}]})
    assert no_format.duration == pytest.approx(4.0) and no_format.has_video and not no_format.has_audio
    assert (no_format.width, no_format.height) == (320, 240)


# ---- ffmpeg có tiến độ ----

pytestmark_ffmpeg = pytest.mark.skipif(not mb.HAVE_FFMPEG, reason="cần ffmpeg và ffprobe")


@pytestmark_ffmpeg
def test_run_ffmpeg_progress_reports_fractions(tmp_path: Path) -> None:
    src = mb.write_wav(tmp_path / "in.wav", mb.speech_like(3.0, 16_000), 16_000)
    seen: list[tuple[float, str | None]] = []
    fftools.run_ffmpeg_progress(["-i", str(src), "-c:a", "pcm_s16le", str(tmp_path / "out.wav")], total_s=3.0,
                                progress=lambda f, m: seen.append((f, m)),
                                message="Đã xử lý {done}/{total} giây")
    assert seen and all(0.0 <= f <= 1.0 for f, _ in seen)
    assert seen[-1][0] == pytest.approx(1.0, abs=0.02)
    assert seen[-1][1] is not None and seen[-1][1].endswith("/3 giây")
    assert sf.info(str(tmp_path / "out.wav")).duration == pytest.approx(3.0, abs=0.001)


@pytestmark_ffmpeg
def test_run_ffmpeg_progress_errors_carry_stderr_tail(tmp_path: Path) -> None:
    with pytest.raises(AdapterError) as ei:
        fftools.run_ffmpeg_progress(["-i", str(tmp_path / "khong_co.wav"), str(tmp_path / "o.wav")],
                                    total_s=1.0)
    assert ei.value.code == "FFMPEG_FAILED"
    assert "khong_co.wav" in ei.value.details["stderr_tail"]
    with pytest.raises(AdapterError) as ei2:
        fftools.run_ffmpeg_progress(["-version"], total_s=None, ffmpeg="/khong/co/ffmpeg")
    assert ei2.value.code == "FFMPEG_FAILED"


@pytestmark_ffmpeg
def test_run_ffmpeg_progress_timeout_kills_process(tmp_path: Path) -> None:
    with pytest.raises(AdapterError) as ei:
        fftools.run_ffmpeg_progress(["-re", "-f", "lavfi", "-i", "sine=d=30", "-f", "null", "-"],
                                    total_s=30.0, timeout=0.5)
    assert ei.value.code == "FFMPEG_FAILED" and "quá" in str(ei.value)


@pytestmark_ffmpeg
def test_run_ffmpeg_log_returns_info_stderr(tmp_path: Path) -> None:
    src = mb.write_wav(tmp_path / "in.wav", mb.speech_like(1.0, 16_000), 16_000)
    stderr = fftools.run_ffmpeg_log(["-i", str(src), "-af", "volumedetect", "-f", "null", "-"])
    assert "mean_volume" in stderr
    with pytest.raises(AdapterError):
        fftools.run_ffmpeg_log(["-i", str(tmp_path / "x.wav"), "-f", "null", "-"])
