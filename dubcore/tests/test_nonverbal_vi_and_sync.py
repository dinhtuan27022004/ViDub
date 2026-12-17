"""Câu dịch toàn thán từ giữ tiếng gốc (góp ý 24/11/2026, docs/adr/1017) và lệnh đo đồng bộ
python -m dubcore.bench sync (docs/adr/1015)."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Iterator

import media_builder as mb
import numpy as np
import pytest
import soundfile as sf

from dubcore.adapters.mix.ffmpeg_mix import FfmpegMix
from dubcore.bench import sync
from dubcore.core import jobfile
from dubcore.mix import mix_and_render
from dubcore.translate.nonverbal import has_nonverbal_run, is_vi_interjection, vi_keep_allowed


@pytest.mark.parametrize("text,expected", [
    ("Ha ha ha ha!", True), ("Aaaaa!", True), ("Hừ.", True), ("Ối!", True), ("Khà khà", True),
    ("Không vội, ha ha!", False), ("Dạ", False), ("Ừ", False), ("Vâng.", False), ("", False),
])
def test_vi_interjection(text: str, expected: bool) -> None:
    assert is_vi_interjection(text) is expected


def test_vi_keep_only_for_short_or_nonverbal_source() -> None:
    assert vi_keep_allowed("啊啊啊啊啊啊", "A a a!")
    assert vi_keep_allowed("嗯", "Hừm.")
    assert not vi_keep_allowed("大人着了吗", "Hả?")    # câu gốc có lời: dịch hỏng, không phải không lời
    assert not vi_keep_allowed("啊", "Đi thôi!")


def test_nonverbal_run_inside_line() -> None:
    assert has_nonverbal_run("不急一会儿你们会抢着说的哈哈哈哈")
    assert has_nonverbal_run("No way! Hahaha")
    assert not has_nonverbal_run("你胡说什么")


@pytest.fixture(scope="module")
def work(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    yield from mb.fast_tmpdir(tmp_path_factory.mktemp("sync"))


@pytest.mark.skipif(not mb.HAVE_FFMPEG, reason="cần ffmpeg và ffprobe")
def test_sync_report_after_mix(work: Path) -> None:
    clips = {"tts/1.wav": mb.tts_clip(work / "s1.wav", 1.8, f0=140, seed=1),
             "tts/2.wav": mb.tts_clip(work / "s2.wav", 1.0, f0=140, seed=2)}
    segs = [mb.tts_segment(1, 1.0, 3.0, "tts/1.wav"), mb.tts_segment(2, 6.0, 9.0, "tts/2.wav")]
    segs[1]["text"] = "哈哈哈哈"
    jd = mb.mix_job(work, "sync", segments=segs, clips=clips)
    sr = 44_100
    vocals = np.zeros((int(12 * sr), 2), np.float32)
    for a, b in ((1.0, 3.0), (6.0, 9.0)):
        vocals[int(a * sr):int(b * sr)] += (mb.speech_like(b - a, sr, 150.0, 0.2, 3))[:, None]
    sf.write(str(jd / jobfile.VOCALS), vocals, sr, subtype="PCM_16")
    res = mix_and_render(FfmpegMix(ducking="none"), jobfile.load(jd), jd, 1, loudness_target="fixed")
    with jobfile.edit(jd) as job:
        for seg in job["segments"]:
            seg["tts"].update(res["timing"][str(seg["id"])])
    summary, rows = sync.sync_report(jd)
    assert summary["dubbed"] == 2 and summary["nonverbal_tts"] == [2]
    assert 0.0 < summary["coverage"] <= 1.0 and summary["early_gt_1s"] == 1     # câu 2: giọng 1 s cho khe 3 s
    assert summary["level_measured"] == 2 and summary["level_within_2db"] >= 1
    out = sync.write_report(summary, rows, work / "eval")
    assert out.is_file() and (work / "eval" / "sync_segments.csv").is_file()
    tpl = work / "labels.csv"
    assert sync.write_label_template(jobfile.load(jd), tpl) == 0      # câu tổng hợp không có words
    with open(tpl, encoding="utf-8") as fh:
        assert next(csv.reader(fh)) == list(sync.LABEL_FIELDS)


def test_speaker_scores_greedy_mapping() -> None:
    job = {"segments": [{"id": 1, "start": 0.0, "end": 2.0, "speaker": "SPK_0", "text": "a"},
                        {"id": 2, "start": 2.0, "end": 4.0, "speaker": "SPK_1", "text": "b"}]}
    labels = [{"segment_id": 1, "start": 0.1, "end": 0.5, "speaker": "Vua"},
              {"segment_id": 1, "start": 1.0, "end": 1.5, "speaker": "Vua"},
              {"segment_id": 1, "start": 1.6, "end": 1.9, "speaker": "Tù"},
              {"segment_id": 2, "start": 2.5, "end": 3.0, "speaker": "Tù"}]
    got = sync.speaker_scores(job, labels)
    assert got["word_accuracy"] == pytest.approx(0.75) and got["multi_speaker_segments_true"] == 1
