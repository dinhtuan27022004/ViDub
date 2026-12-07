"""Nói theo cụm (docs/adr/1016): chia cụm theo chỗ ngừng, chia câu Việt theo cụm, cắt file tts thành mảnh,
đặt từng mảnh tại chỗ cụm gốc bắt đầu."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterator

import media_builder as mb
import numpy as np
import pytest
import soundfile as sf

from dubcore.adapters.mix.ffmpeg_mix import FfmpegMix
from dubcore.audio.levels import activity
from dubcore.core import jobfile
from dubcore.core.timing import phrases
from dubcore.mix import mix_and_render
from dubcore.mix.render import piece_specs
from dubcore.translate.phrasing import (
    PhraseItem,
    assign_vi_phrases,
    parse_alignment,
    phrase_item,
    split_by_weights,
    valid_parts,
)
from dubcore.tts.pieces import find_cuts, phrase_parts, pieces_block, tts_text


def _words(spans: list[tuple[float, float]], prefix: str = "w") -> list[dict[str, Any]]:
    return [{"w": f"{prefix}{i}", "start": a, "end": b} for i, (a, b) in enumerate(spans)]


def _seg(words: list[dict[str, Any]], **kw: Any) -> dict[str, Any]:
    seg = {"id": 7, "start": words[0]["start"] - 0.1, "end": words[-1]["end"] + 0.1, "text": "x",
           "words": words}
    seg.update(kw)
    return seg


def test_phrases_split_at_pauses_and_merge_short() -> None:
    words = _words([(1.0, 1.4), (1.45, 1.9), (2.5, 3.0), (3.05, 3.2), (4.0, 4.1), (5.0, 5.6)])
    got = phrases(_seg(words))
    # 1,9 -> 2,5 ngừng 0,6 s: cụm mới; 4,0–4,1 ngắn hơn 0,3 s gộp vào cụm kề có khoảng ngừng nhỏ hơn
    assert [(p.start, p.end, p.w0, p.w1) for p in got] == [(1.0, 1.9, 0, 1), (2.5, 4.1, 2, 4),
                                                            (5.0, 5.6, 5, 5)]
    assert phrases({"id": 1, "start": 0, "end": 1, "text": "", "words": []}) == []
    many = _words([(float(i), i + 0.5) for i in range(20)])
    assert len(phrases(_seg(many), max_phrases=5)) == 5


def test_split_by_weights_prefers_punctuation() -> None:
    vi = "Ta vừa đến đây, bên kia đã không nhịn được rồi."
    parts = split_by_weights(vi, [1.0, 1.0])
    assert parts == ["Ta vừa đến đây,", "bên kia đã không nhịn được rồi."]
    assert valid_parts(vi, parts, 2)
    assert split_by_weights("Mở!", [1.0, 1.0]) is None
    three = split_by_weights("một hai ba bốn năm sáu bảy tám chín mười", [1, 1, 3])
    assert three is not None and len(three) == 3 and len(three[2].split()) >= 5


def test_parse_alignment_rejects_changed_words() -> None:
    items = [PhraseItem(1, ["掌心", "伤疤"], [1.0, 1.0], "Lòng bàn tay có vết sẹo."),
             PhraseItem(2, ["a", "b"], [1.0, 1.0], "Xin chào bạn.")]
    text = '{"1": "Lòng bàn tay ｜ có vết sẹo.", "2": "Xin chào ｜ cậu."}'
    got = parse_alignment(text, items)
    assert got == {1: ["Lòng bàn tay", "có vết sẹo."]}


class _Aligner:
    def __init__(self) -> None:
        self.calls = 0

    def align_phrases(self, items: list[PhraseItem], src_lang: str) -> dict[int, list[str]]:
        self.calls += 1
        return {it.id: ["sai", "hoàn toàn"] for it in items}      # đổi chữ: phải dùng luật lùi


def test_assign_vi_phrases_falls_back_and_keeps_valid() -> None:
    words = _words([(1.0, 2.0), (3.0, 4.0)], "字")
    seg = _seg(words, vi="Câu thứ nhất, câu thứ hai.", text="字0字1")
    single = {"id": 8, "start": 0, "end": 1, "text": "a", "vi": "Một.", "words": _words([(0.1, 0.9)])}
    aligner = _Aligner()
    out = assign_vi_phrases(aligner, [seg, single], "zh")
    assert out[8] is None and out[7] == ["Câu thứ nhất,", "câu thứ hai."] and aligner.calls == 1
    seg["vi_phrases"] = out[7]
    assert assign_vi_phrases(aligner, [seg], "zh")[7] == out[7] and aligner.calls == 1   # còn khớp: giữ
    it = phrase_item(seg)
    assert it is not None and it.source == ["字0", "字1"] and it.k == 2


def test_tts_text_adds_commas_at_boundaries() -> None:
    assert tts_text(["Ta biết", "ngươi là ai.", "Đi đi"]) == "Ta biết, ngươi là ai. Đi đi"
    words = _words([(1.0, 2.0), (3.0, 4.0)])
    seg = _seg(words, vi="Một hai ba, bốn năm sáu.", vi_phrases=["sai lệch", "không khớp"])
    got = phrase_parts(seg)
    assert got is not None and got[0] == ["Một hai ba,", "bốn năm sáu."]   # vi_phrases cũ không khớp vi


def _speechy(seconds: float, sr: int, seed: int) -> np.ndarray:
    return mb.speech_like(seconds, sr, 150.0, 0.3, seed)


def test_find_cuts_uses_silences() -> None:
    sr = 24_000
    x = np.concatenate([np.zeros(1200, np.float32), _speechy(1.0, sr, 1),
                        np.zeros(int(0.25 * sr), np.float32),
                        _speechy(2.0, sr, 2), np.zeros(int(0.2 * sr), np.float32), _speechy(1.0, sr, 3),
                        np.zeros(1200, np.float32)])
    cuts, mode = find_cuts(x, sr, [1.0, 2.0, 1.0])
    assert mode == "silence" and len(cuts) == 2
    assert 1.05 < cuts[0] < 1.3 and 3.3 < cuts[1] < 3.5


def test_find_cuts_energy_fallback_without_silence() -> None:
    sr = 24_000
    x = _speechy(3.0, sr, 4)
    cuts, mode = find_cuts(x, sr, [1.0, 1.0])
    assert mode == "energy" and 1.2 < cuts[0] < 1.8


def test_piece_specs_validate_and_extend() -> None:
    seg = {"id": 1, "start": 0.0, "end": 9.0, "tts": {"audio": "tts/1.wav", "pieces": [
        {"start": 1.0, "end": 2.0, "file_start": 0.0, "file_end": 1.2},
        {"start": 2.1, "end": 3.0, "file_start": 1.2, "file_end": 2.0}]}}
    specs = piece_specs(seg, next_onset=3.2)
    assert [s["extend"] for s in specs] == [0.05, 0.15]
    bad = {"tts": {"pieces": [{"start": 2.0, "end": 3.0, "file_start": 1.0, "file_end": 2.0},
                              {"start": 1.0, "end": 1.5, "file_start": 2.0, "file_end": 3.0}]}}
    assert piece_specs(bad, None) == []


@pytest.fixture(scope="module")
def work(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    yield from mb.fast_tmpdir(tmp_path_factory.mktemp("phrase"))


@pytest.mark.skipif(not mb.HAVE_FFMPEG, reason="cần ffmpeg và ffprobe")
def test_pieces_are_placed_at_phrase_onsets(work: Path) -> None:
    """Giọng Việt đọc liền 2 đoạn (1,0 s + 1,0 s, ngừng 0,25 s) cho câu gốc có hai cụm 1–2 s và 5–6 s: sau khi
    cắt và đặt, giọng Việt im trong khoảng ngừng 2,3–4,9 s của diễn viên và có tiếng lại từ 5 s."""
    sr = 24_000
    x = np.concatenate([np.zeros(1200, np.float32), _speechy(1.0, sr, 5),
                        np.zeros(int(0.25 * sr), np.float32),
                        _speechy(1.0, sr, 6), np.zeros(1200, np.float32)])
    clip = mb.write_wav(work / "p1.wav", x, sr)
    seg = mb.tts_segment(1, 0.9, 6.1, "tts/1.wav")
    seg["words"] = [{"w": "a", "start": 1.0, "end": 2.0}, {"w": "b", "start": 5.0, "end": 6.0}]
    seg["vi"] = "một hai, ba bốn."
    jd = mb.mix_job(work, "pieces", segments=[seg], clips={"tts/1.wav": clip})
    job = jobfile.load(jd)
    parts, found = phrase_parts(job["segments"][0]) or ([], [])
    block = pieces_block(jd / "tts/1.wav", parts, found)
    with jobfile.edit(jd) as j:
        j["segments"][0]["tts"].update(block)
    res = mix_and_render(FfmpegMix(), jobfile.load(jd), jd, 1, level_match=False, loudness_target="fixed")
    assert res["timing"]["1"]["pieces_placed"][1]["placed_start"] == pytest.approx(5.0, abs=0.05)
    voice, vsr = sf.read(str(jd / "mix/vi_voice.wav"), dtype="float32", always_2d=True)
    act = activity(voice, vsr)
    frame = 0.05
    assert not act[int(2.5 / frame):int(4.8 / frame)].any()
    assert act[int(5.1 / frame):int(5.8 / frame)].mean() > 0.8


# ---- nói tự nhiên: ngắt ở chỗ người Việt ngừng, giữ khoảng ngừng gốc (docs/adr/1025) ----


def test_natural_parts_keeps_only_punctuated_or_long_pauses() -> None:
    from dubcore.core.timing import Phrase
    from dubcore.tts.pieces import natural_parts

    found = [Phrase(0.0, 1.0, 0, 1), Phrase(1.5, 2.5, 2, 3), Phrase(3.0, 4.0, 4, 5), Phrase(6.0, 7.0, 6, 7)]
    parts = ["Trước đó các ngươi nói", "về hình phạt,", "có ai", "nghe nói..."]
    merged, groups = natural_parts(parts, found)
    # "nói | về" (ngừng 0,5 s, không dấu câu): gộp; "phạt, | có": giữ; "có ai | nghe" (ngừng 2 s): giữ
    assert merged == ["Trước đó các ngươi nói về hình phạt,", "có ai", "nghe nói..."]
    assert [(g.start, g.end, g.w0, g.w1) for g in groups] == [(0.0, 2.5, 0, 3), (3.0, 4.0, 4, 5),
                                                              (6.0, 7.0, 6, 7)]
    assert " ".join(merged) == " ".join(parts)


def test_phrase_parts_without_natural_break_reads_whole_line() -> None:
    words = _words([(1.0, 2.0), (2.5, 3.5)])
    seg = _seg(words, vi="Ta biết ngươi là ai", vi_phrases=["Ta biết", "ngươi là ai"])
    assert phrase_parts(seg) is None          # ngừng 0,5 s giữa "biết | ngươi": không tách mảnh
    seg2 = _seg(words, vi="Ta biết, ngươi là ai", vi_phrases=["Ta biết,", "ngươi là ai"])
    got = phrase_parts(seg2)
    assert got is not None and got[0] == ["Ta biết,", "ngươi là ai"]


def test_find_cuts_never_leaves_a_sliver_piece() -> None:
    """Đoạn giữa ngắn (1 trên 13 âm tiết, dự tính 0,46 s), có hai khoảng lặng sát nhau ở 2,77 và 2,89 s: trước
    đây điểm cắt thứ hai rơi vào 2,89 s, mảnh giữa chỉ còn 0,12 s ("thì gân cốt" còn 0,06 s ở job thật)."""
    sr = 24_000
    gap = np.zeros(int(0.08 * sr), np.float32)
    x = np.concatenate([_speechy(2.73, sr, 7), gap, _speechy(0.04, sr, 8), gap, _speechy(3.0, sr, 9)])
    cuts, _mode = find_cuts(x, sr, [6.0, 1.0, 6.0])
    assert len(cuts) == 2 and cuts[1] - cuts[0] >= 0.4 * 0.46, cuts


def test_piece_specs_merge_broken_piece() -> None:
    pieces = [{"start": 1.0, "end": 2.0, "file_start": 0.0, "file_end": 1.0, "text": "đi vài lần"},
              {"start": 2.5, "end": 3.0, "file_start": 1.0, "file_end": 1.06, "text": "thì gân cốt"},
              {"start": 3.5, "end": 5.0, "file_start": 1.06, "file_end": 2.5,
               "text": "cũng sẽ bị nướng chín."}]
    specs = piece_specs({"tts": {"pieces": pieces}}, None)
    assert [(s["start"], s["end"], s["file_start"], s["file_end"]) for s in specs] == [
        (1.0, 2.0, 0.0, 1.0), (2.5, 5.0, 1.0, 2.5)]
    two = {"tts": {"pieces": pieces[:1] + [{**pieces[1], "file_end": 1.02}]}}
    assert piece_specs(two, None) == []       # gộp xong chỉ còn một mảnh: đặt cả câu


def _plan(start: float, dur: float, piece: int, pause: float | None) -> Any:
    from dubcore.mix.plan import ClipPlan

    return ClipPlan(index=piece, wav_path=Path("x.wav"), start=start, target=2.0, pre_speedup=1.0,
                    sample_rate=24_000, speech_start=0.0, speech_end=dur, trim_start=0.0, atempo=1.0,
                    segment_id=1, piece=piece, pause_before=pause)


def test_sequence_pieces_keeps_actor_pause() -> None:
    from dubcore.mix.plan import sequence_pieces

    plans = [_plan(0.0, 0.5, 0, None), _plan(3.0, 1.0, 1, 1.0)]   # cụm gốc 0-2 s, ngừng 1 s, cụm 3-4 s
    assert sequence_pieces(plans)[1].start == 3.0                  # cách cũ: chờ tới mốc gốc (lặng 2,5 s)
    kept = sequence_pieces(plans, keep_pauses=True, max_lead=2.0)
    assert kept[1].start == pytest.approx(1.5)                     # dứt 0,5 s + ngừng 1 s
    assert sequence_pieces(plans, keep_pauses=True, max_lead=1.0)[1].start == pytest.approx(2.0)
    long_first = [_plan(0.0, 3.5, 0, None), _plan(3.0, 1.0, 1, 1.0)]
    assert sequence_pieces(long_first, keep_pauses=True)[1].start == pytest.approx(3.54)


def test_borrowed_target_uses_room_after_line() -> None:
    from dubcore.tts.stage import borrowed_target

    seg = {"id": 1, "start": 1.0, "end": 2.0, "words": [{"w": "a", "start": 1.0, "end": 2.0}]}
    nxt = {"id": 2, "start": 2.3, "end": 3.0}
    far = {"id": 2, "start": 5.0, "end": 6.0}
    assert borrowed_target(seg, 1.0, 0.9, [seg, far]) == 1.0              # vừa khe: giữ nguyên
    assert borrowed_target(seg, 1.0, 1.8, [seg, far]) == pytest.approx(1.4)   # lấn tối đa 0,4 s
    assert borrowed_target(seg, 1.0, 1.2, [seg, far]) == pytest.approx(1.2)   # chỉ lấn phần cần
    assert borrowed_target(seg, 1.0, 1.8, [seg, nxt]) == pytest.approx(1.15)  # dừng trước câu sau 0,15 s
    tight = {"id": 2, "start": 2.1, "end": 3.0}
    assert borrowed_target(seg, 1.0, 1.8, [seg, tight]) == 1.0


def test_borrow_can_be_disabled() -> None:
    from dubcore.tts.stage import borrowed_target

    seg = {"id": 1, "start": 1.0, "end": 2.0, "words": [{"w": "a", "start": 1.0, "end": 2.0}]}
    assert borrowed_target(seg, 1.0, 1.8, [seg], max_s=0.0) == 1.0
    assert borrowed_target(seg, 1.0, 1.8, [seg], max_s=0.2) == pytest.approx(1.2)


# ---- chỗ ngắt không làm giọng cụt (docs/adr/1026) ----


def test_pieces_block_cuts_only_at_real_pauses(tmp_path: Path) -> None:
    """Ba đoạn Việt; TTS ngừng 0,25 s ở ranh giới thứ nhất, đọc liền ở ranh giới thứ hai: chỉ cắt ở chỗ ngừng,
    hai đoạn sau gộp lại (không cắt ngang tiếng)."""
    from dubcore.core.timing import Phrase

    sr = 24_000
    pause = np.zeros(int(0.25 * sr), np.float32)
    x = np.concatenate([np.zeros(1200, np.float32), _speechy(1.0, sr, 11), pause, _speechy(2.0, sr, 12),
                        np.zeros(1200, np.float32)])
    path = mb.write_wav(tmp_path / "p.wav", x, sr)
    found = [Phrase(1.0, 2.0, 0, 1), Phrase(3.0, 4.0, 2, 3), Phrase(5.0, 6.0, 4, 5)]
    block = pieces_block(path, ["Một hai ba,", "bốn năm sáu,", "bảy tám chín."], found)
    assert block["split_mode"] == "silence" and len(block["pieces"]) == 2
    assert block["pieces"][1]["text"] == "bốn năm sáu, bảy tám chín."
    assert (block["pieces"][1]["start"], block["pieces"][1]["end"]) == (3.0, 6.0)
    assert 1.05 < block["pieces"][0]["file_end"] < 1.3
    solid = mb.write_wav(tmp_path / "s.wav", _speechy(3.0, sr, 13), sr)
    assert pieces_block(solid, ["Một hai,", "ba bốn."], found[:2]) == {"pieces": [], "split_mode": "none"}


def test_piece_specs_merge_cut_inside_speech(tmp_path: Path) -> None:
    sr = 24_000
    x = np.concatenate([_speechy(1.0, sr, 14), np.zeros(int(0.2 * sr), np.float32), _speechy(1.5, sr, 15)])
    path = mb.write_wav(tmp_path / "c.wav", x, sr)
    seg = {"tts": {"pieces": [
        {"start": 1.0, "end": 2.0, "file_start": 0.0, "file_end": 1.1},     # cắt giữa khoảng lặng
        {"start": 2.5, "end": 3.2, "file_start": 1.1, "file_end": 1.9},     # cắt giữa tiếng
        {"start": 3.6, "end": 4.5, "file_start": 1.9, "file_end": 2.7}]}}
    specs = piece_specs(seg, None, path)
    assert [(s["file_start"], s["file_end"]) for s in specs] == [(0.0, 1.1), (1.1, 2.7)]
    assert len(piece_specs(seg, None)) == 3        # không có file thì không xét


def test_unify_piece_tempo_one_speed_per_line() -> None:
    from dubcore.mix.plan import ClipPlan, PieceClip, unify_piece_tempo

    def plan(i: int, dur: float, target: float, atempo: float) -> ClipPlan:
        return ClipPlan(index=i, wav_path=Path("x.wav"), start=float(i * 3), target=target, pre_speedup=1.0,
                        sample_rate=24_000, speech_start=0.0, speech_end=dur, trim_start=0.0, atempo=atempo,
                        segment_id=1, piece=i)

    clips = [PieceClip(wav_path=Path("x.wav"), start=float(i * 3), target_duration=1.0, piece=i,
                       segment_id=1, min_atempo=0.95, max_atempo=1.25) for i in range(2)]
    plans = [plan(0, 1.4, 1.0, 1.25), plan(1, 0.6, 1.0, 0.95)]      # vế trước nhanh, vế sau chậm
    out = unify_piece_tempo(plans, clips)
    assert out[0].atempo == out[1].atempo == 1.0                  # (1,4 + 0,6) / (1 + 1)
    slow = unify_piece_tempo([plan(0, 0.5, 1.0, 0.95), plan(1, 0.5, 1.0, 0.95)], clips)
    assert slow[0].atempo == slow[1].atempo == 0.95


@pytest.mark.skipif(not mb.HAVE_FFMPEG, reason="cần ffmpeg và ffprobe")
def test_piece_keeps_tail_and_onset_up_to_cut(work: Path) -> None:
    """Mảnh giữ phần tắt dần sau chỗ hết tiếng tới điểm cắt (tối đa 0,3 s) thay vì xén sau 40 ms."""
    from dubcore.mix.plan import PIECE_EDGE_MAX_S, PieceClip, plan_clip

    sr = 24_000
    t = np.arange(int(0.6 * sr)) / sr
    decay = (0.3 * np.exp(-t / 0.08) * np.sin(2 * np.pi * 180 * t)).astype(np.float32)   # đuôi tắt dần
    x = np.concatenate([_speechy(1.0, sr, 16), decay, _speechy(1.0, sr, 17)])
    path = mb.write_wav(work / "tail.wav", x, sr)
    first = plan_clip(PieceClip(wav_path=path, start=1.0, target_duration=1.0, src_start=0.0, src_end=1.6,
                                piece=0, segment_id=1), 0)
    assert first.trim_end == pytest.approx(min(1.6, first.speech_end + PIECE_EDGE_MAX_S))
    second = plan_clip(PieceClip(wav_path=path, start=3.0, target_duration=1.0, src_start=1.3, src_end=2.6,
                                 piece=1, segment_id=1), 1)
    assert second.trim_start == pytest.approx(max(1.3, second.speech_start - PIECE_EDGE_MAX_S))
