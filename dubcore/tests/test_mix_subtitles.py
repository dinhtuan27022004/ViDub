"""render_subtitles: SRT/VTT theo mục Giao diện nội bộ (thuần Python)."""

from __future__ import annotations

import subprocess
import sys
from typing import Any

import pytest

from dubcore.mix import render_subtitles
from dubcore.mix.subtitles import default_speaker_name, format_timestamp

SEGS: list[dict[str, Any]] = [
    {"id": 13, "start": 86.4, "end": 88.95, "speaker": "SPK_1", "text": "路上堵车了，对不起。",
     "vi": "Đường kẹt xe quá, xin lỗi nhé."},
    {"id": 12, "start": 83.42, "end": 86.1, "speaker": "SPK_0", "text": "你怎么现在才来？",
     "vi": "Sao giờ anh mới tới?"},
]
NAMES = {"SPK_0": "Lão Trương", "SPK_1": "Nhân vật 2"}


def test_srt_numbered_by_start_with_speaker_names() -> None:
    out = render_subtitles(SEGS, "srt", "vi", NAMES)
    assert out == ("1\n00:01:23,420 --> 00:01:26,100\n[Lão Trương] Sao giờ anh mới tới?\n\n"
                   "2\n00:01:26,400 --> 00:01:28,950\n[Nhân vật 2] Đường kẹt xe quá, xin lỗi nhé.\n")


def test_vtt_header_dot_and_both_fields() -> None:
    out = render_subtitles(SEGS, "vtt", "both")
    assert out.startswith("WEBVTT\n\n1\n00:01:23.420 --> 00:01:26.100\n")
    assert "Sao giờ anh mới tới?\n你怎么现在才来？\n" in out
    assert out.endswith("Đường kẹt xe quá, xin lỗi nhé.\n路上堵车了，对不起。\n")
    assert render_subtitles(SEGS, "vtt", "text").count("\n\n") == 2


def test_api_style_segments_and_name_lookup() -> None:
    api = [{"id": "seg_00002", "idx": 2, "start": 1.0, "end": 2.0, "speaker": "spk_1", "vi": "Hai"},
           {"id": "seg_00001", "idx": 1, "start": 1.0, "end": 1.5, "speaker": "spk_0", "vi": "Một"},
           {"id": "seg_00003", "idx": 3, "start": 3.0, "end": 4.0, "speaker": None, "vi": "Ba"}]
    out = render_subtitles(api, "srt", "vi", {"spk_0": "An"})
    blocks = out.strip().split("\n\n")
    assert blocks[0].splitlines()[2] == "[An] Một"          # cùng start thì câu kết thúc sớm trước
    assert blocks[1].splitlines()[2] == "[Nhân vật 2] Hai"  # thiếu tên: tên mặc định như API
    assert blocks[2].splitlines()[2] == "Ba"
    assert default_speaker_name("SPK_2") == "Nhân vật 3" and default_speaker_name("x") is None


def test_skips_empty_and_cleans_text() -> None:
    segs = [{"id": 1, "start": 0.0, "end": 1.0, "text": "a", "vi": None},
            {"id": 2, "start": 1.0, "end": 2.0, "text": "b", "vi": "  dòng một\n\ndòng hai  "},
            {"id": 3, "start": 2.0, "end": 2.0, "text": "c", "vi": "x < y & z > w"}]
    srt = render_subtitles(segs, "srt", "vi")
    assert srt.startswith("1\n00:00:01,000 --> 00:00:02,000\ndòng một dòng hai\n")
    assert "2\n00:00:02,000 --> 00:00:02,001\nx < y & z > w\n" in srt
    assert "x &lt; y &amp; z &gt; w" in render_subtitles(segs, "vtt", "vi")
    assert render_subtitles([], "srt") == "" and render_subtitles([], "vtt") == "WEBVTT\n"
    assert render_subtitles(segs, "srt", "text").count("-->") == 3


def test_timestamps() -> None:
    assert format_timestamp(3725.5) == "01:02:05,500"
    assert format_timestamp(83.42, "vtt") == "00:01:23.420"
    assert format_timestamp(-1) == "00:00:00,000" and format_timestamp(0.0004) == "00:00:00,000"
    assert format_timestamp(59.9996) == "00:01:00,000"


def test_invalid_arguments() -> None:
    with pytest.raises(ValueError):
        render_subtitles(SEGS, "ass", "vi")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        render_subtitles(SEGS, "srt", "en")  # type: ignore[arg-type]


def test_pure_python_import() -> None:
    code = ("import sys; from dubcore.mix import render_subtitles; "
            "assert 'numpy' not in sys.modules and 'soundfile' not in sys.modules, sorted(sys.modules)")
    subprocess.run([sys.executable, "-c", code], check=True)
