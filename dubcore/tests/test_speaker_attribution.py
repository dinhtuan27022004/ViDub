"""Gán người nói có LLM đọc kịch bản (docs/adr/1017): đơn vị lời, luật hợp nhất, chia lại câu, đọc câu trả lời
của LLM, chạy theo cửa sổ."""

from __future__ import annotations

import json
from typing import Any

import pytest

from dubcore.audio.attribution import (
    AttributionPolicy,
    Decision,
    LLMResult,
    Unit,
    accepted_merges,
    build_units,
    fuse,
    punctuated_text,
    regroup,
)
from dubcore.audio.diarize import relabel
from dubcore.core.interfaces import SpeakerTurn
from dubcore.translate.attribution import ask_attribution, parse_attribution, short_labels, windows


def _w(w: str, a: float, b: float) -> dict[str, Any]:
    return {"w": w, "start": a, "end": b}


def _seg(sid: int, words: list[dict[str, Any]], text: str) -> dict[str, Any]:
    return {"id": sid, "start": words[0]["start"], "end": words[-1]["end"], "text": text, "words": words,
            "asr_confidence": 0.9}


TURNS = [SpeakerTurn(0.0, 5.0, "A"), SpeakerTurn(5.0, 5.4, "B"), SpeakerTurn(5.4, 12.0, "A"),
         SpeakerTurn(12.0, 20.0, "B")]


def _segments() -> list[dict[str, Any]]:
    s1 = _seg(1, [_w("会说话的", 1.0, 2.0), _w("一个人", 2.0, 3.0), _w("就够了", 3.0, 4.6),
                  _w("是", 5.1, 5.3)], "会说话的一个人就够了是")
    s2 = _seg(2, [_w("不急", 6.0, 6.8), _w("说的", 6.9, 8.0), _w("哈哈哈哈", 8.6, 10.0)], "不急说的哈哈哈哈")
    s3 = _seg(3, [_w("你", 12.5, 13.0), _w("胡说", 13.0, 14.0), _w("那", 14.15, 14.3)], "你胡说那")
    s4 = _seg(4, [_w("灭门之苦呢", 15.5, 17.0)], "灭门之苦呢")
    return [s1, s2, s3, s4]


def test_build_units_split_at_label_changes_and_pauses() -> None:
    units = build_units(_segments(), TURNS)
    texts = [(u.seg_id, u.text, u.label) for u in units]
    assert texts == [(1, "会说话的一个人就够了", "A"), (1, "是", "B"), (2, "不急说的", "A"),
                     (2, "哈哈哈哈", "A"), (3, "你胡说那", "B"), (4, "灭门之苦呢", "B")]
    assert units[3].nonverbal and not units[2].nonverbal
    assert units[0].share == pytest.approx(1.0)


def _units_with_sims() -> list[Unit]:
    units = build_units(_segments(), TURNS)
    for u in units:
        u.sims = {"A": 0.9, "B": 0.5} if u.label == "A" else {"A": 0.5, "B": 0.9}
    return units


def test_fuse_llm_wins_on_weak_units_only() -> None:
    units = _units_with_sims()
    llm = LLMResult(decisions={
        0: Decision(speaker="B", confidence=0.9, reason="trái ý"),   # đơn vị dài, âm học chắc: mâu thuẫn
        1: Decision(speaker="C", confidence=0.9),                           # nhãn lạ: bỏ qua
        3: Decision(speaker="A", confidence=0.9, nonverbal=True),
        4: Decision(speaker="A", confidence=0.4),                           # LLM không chắc: giữ âm học
        5: Decision(speaker="NEW", confidence=0.9),                         # giống tâm B: không nhận NEW
    })
    weak = units[1]
    weak.sims = {"A": 0.8, "B": 0.79}
    llm.decisions[1] = Decision(speaker="A", confidence=0.85, reason="thuộc hạ đáp")
    fin = fuse(units, llm, AttributionPolicy(llm_speaker=True))
    assert fin[0].speaker == "A" and fin[0].conflict and fin[0].source == "acoustic"
    assert fin[1].speaker == "A" and fin[1].source == "llm"
    assert fin[3].nonverbal and fin[3].nonverbal_by == "rule"
    assert fin[4].speaker == "B" and fin[4].source == "acoustic"
    assert fin[5].speaker == "B" and fin[5].conflict
    assert fuse(units, None, AttributionPolicy(llm_speaker=True))[1].speaker == "B"


def test_fuse_default_keeps_acoustic_speaker_but_uses_llm_nonverbal() -> None:
    """Mặc định (ADR 1030): người nói luôn là nhãn diarizer, không cờ mâu thuẫn, không NEW, không gộp; LLM
    vẫn đánh dấu không lời và kết câu."""
    units = _units_with_sims()
    for u in units:
        u.sims = {"A": 0.88, "B": 0.87}                    # đủ giống để gộp nếu LLM được quyết
    units[1].sims = {"A": 0.2, "B": 0.3}                   # đủ lạ để nhận NEW nếu LLM được quyết
    llm = LLMResult(decisions={
        0: Decision(speaker="B", confidence=0.9, reason="trái ý"),
        1: Decision(speaker="NEW", confidence=0.95),
        2: Decision(speaker="B", confidence=0.95, nonverbal=True, sentence_end=True),
    }, merges=[("A", "B")])
    fin = fuse(units, llm, AttributionPolicy())
    assert [fin[u.uid].speaker for u in units] == [u.label for u in units]
    assert all(f.source == "acoustic" and not f.conflict and f.reason is None for f in fin.values())
    assert fin[2].nonverbal and fin[2].nonverbal_by == "llm" and fin[2].sentence_end
    assert AttributionPolicy.from_cfg({"llm_speaker": True}).llm_speaker
    assert not AttributionPolicy.from_cfg({"enabled": True}).llm_speaker


def test_merges_need_acoustic_agreement() -> None:
    units = _units_with_sims()
    assert accepted_merges(units, [("A", "B")], AttributionPolicy()) == {}
    for u in units:
        u.sims = {"A": 0.88, "B": 0.87}
    got = accepted_merges(units, [("A", "B")], AttributionPolicy())
    assert got in ({"B": "A"}, {"A": "B"})


def test_regroup_splits_laugh_and_joins_lone_word() -> None:
    segs = _segments()
    units = build_units(segs, TURNS)
    llm = LLMResult(decisions={
        1: Decision(speaker="B", confidence=0.9, sentence_end=True),
        2: Decision(speaker="A", confidence=0.9, text="不急,说的."),
        4: Decision(speaker="B", confidence=0.9),
    })
    fin = fuse(units, llm, AttributionPolicy())
    out = relabel(regroup(segs, units, fin, AttributionPolicy(), {2: "不急,说的."}))
    by_text = {s["text"]: s for s in out}
    assert by_text["是"]["id"] != 1 and by_text["会说话的一个人就够了"]["id"] == 1
    laugh = by_text["哈哈哈哈"]
    assert laugh["keep_original"] is True and laugh["keep_original_by"] == "rule"
    assert "不急,说的." in by_text                         # lời có dấu câu của LLM
    # "你胡说那" + "灭门之苦呢": cùng người, cách 1,1 s, đơn vị lẻ ngắn? không (đơn vị 1,9 s): giữ hai câu
    assert any(s["text"] == "灭门之苦呢" for s in out)
    ids = [s["id"] for s in out]
    assert len(ids) == len(set(ids))
    assert {s["speaker"] for s in out} == {"SPK_0", "SPK_1"}
    assert all(s["speaker_source"] in ("acoustic", "llm") for s in out)


def test_regroup_moves_trailing_lone_unit_to_next_line() -> None:
    s1 = _seg(1, [_w("什么苦", 1.0, 2.0), _w("没受过", 2.0, 3.0), _w("那", 3.5, 3.6)], "什么苦没受过那")
    s2 = _seg(2, [_w("灭门之苦呢", 5.0, 6.5)], "灭门之苦呢")
    turns = [SpeakerTurn(0.0, 3.2, "A"), SpeakerTurn(3.2, 7.0, "B")]
    units = build_units([s1, s2], turns)
    assert [u.text for u in units] == ["什么苦没受过", "那", "灭门之苦呢"]
    fin = fuse(units, LLMResult(), AttributionPolicy())
    out = regroup([s1, s2], units, fin, AttributionPolicy())
    assert [s["text"] for s in out] == ["什么苦没受过", "那灭门之苦呢"]
    assert out[1]["id"] == 2 and out[1]["start"] == 3.5 and len(out[1]["words"]) == 2


def test_punctuated_text_only_adds_punctuation() -> None:
    assert punctuated_text("你胡说什么", "你胡说什么!") == "你胡说什么!"
    assert punctuated_text("你胡说什么", "你说什么!") is None
    assert punctuated_text("abc", None) is None


def test_parse_attribution_maps_short_labels() -> None:
    units = build_units(_segments(), TURNS)
    short = short_labels(units)
    assert set(short.values()) == {"P1", "P2"}
    b = short["B"]
    text = json.dumps({"units": {"0": {"s": b, "c": 0.9, "r": "x", "end": "true",
                                       "t": "会说话的一个人就够了."},
                                 "3": {"s": "NEW", "nv": True}, "99": {"s": "P1"}},
                       "merge": [["P1", "P2"]], "fix": [{"u": 4, "from": "胡说", "to": "胡扯"}],
                       "cast": {"P1": "Tần Vương, nam"}}, ensure_ascii=False)
    res = parse_attribution(text, units, short)
    assert res is not None
    assert res.decisions[0].speaker == "B" and res.decisions[0].sentence_end
    assert res.decisions[0].text == "会说话的一个人就够了."
    assert res.decisions[3].speaker == "NEW" and res.decisions[3].nonverbal
    assert 99 not in res.decisions
    assert res.merges and res.corrections[0]["segment"] == 3
    assert parse_attribution("không phải json", units, short) is None


def test_reason_names_speaker_by_spk_label_not_prompt_tag() -> None:
    """Lý do của LLM nhắc P1, P2… (nhãn trong prompt): parse đổi thành {nhãn thô}, relabel đổi thành {SPK_n};
    nhãn P không có trong bảng giữ nguyên để giao diện hiện lời nhắc chung."""
    units = build_units(_segments(), TURNS)
    short = short_labels(units)
    a, b = short["A"], short["B"]
    text = json.dumps({"units": {"0": {"s": b, "c": 0.9, "r": f"Giọng nam, không phải {a} (nữ)"},
                                 "1": {"s": a, "r": "Đáp lời P9"}}}, ensure_ascii=False)
    res = parse_attribution(text, units, short)
    assert res is not None
    assert res.decisions[0].reason == "Giọng nam, không phải {A} (nữ)"
    assert res.decisions[1].reason == "Đáp lời P9"
    pieces = relabel([{"id": 0, "start": 0.0, "end": 5.0, "speaker_raw": "A", "speaker_reason": None},
                      {"id": 1, "start": 5.0, "end": 6.0, "speaker_raw": "B",
                       "speaker_reason": "Giọng nam, không phải {A} (nữ)"},
                      {"id": 2, "start": 6.0, "end": 7.0, "speaker_raw": "B", "speaker_reason": "Đáp lời {Z}"}])
    assert [p["speaker"] for p in pieces] == ["SPK_0", "SPK_1", "SPK_1"]
    assert pieces[1]["speaker_reason"] == "Giọng nam, không phải {SPK_0} (nữ)"
    assert pieces[2]["speaker_reason"] == "Đáp lời {Z}"


def test_windows_cover_all_with_overlap() -> None:
    assert windows(30, 80, 15) == [(0, 30)]
    w = windows(200, 80, 15)
    assert w[0] == (0, 80) and w[-1][1] == 200 and all(b - a <= 80 for a, b in w)
    assert all(w[i + 1][0] == w[i][1] - 15 for i in range(len(w) - 1))


def test_ask_attribution_retries_and_merges_windows() -> None:
    units = build_units(_segments(), TURNS)
    calls: list[int] = []

    def chat(messages: list[dict[str, str]], **_kw: Any) -> str:
        calls.append(len(messages))
        if len(calls) == 1:
            return "không đúng dạng"
        return json.dumps({"units": {str(u.uid): {"s": "P1", "c": 0.7} for u in units}})

    res = ask_attribution(chat, units, "zh", window=80, overlap=15)
    assert calls == [1, 3] and len(res.decisions) == len(units)


def test_lone_word_with_comma_joins_even_if_llm_ends_sentence() -> None:
    s1 = _seg(1, [_w("什么苦", 1.0, 2.0), _w("没受过", 2.0, 3.0), _w("那", 3.5, 3.52)], "什么苦没受过那")
    s2 = _seg(2, [_w("灭门之苦呢", 5.0, 6.5)], "灭门之苦呢")
    turns = [SpeakerTurn(0.0, 3.2, "A"), SpeakerTurn(3.2, 7.0, "B")]
    units = build_units([s1, s2], turns)
    llm = LLMResult(decisions={1: Decision(speaker="B", confidence=0.8, sentence_end=True, text="那,")})
    fin = fuse(units, llm, AttributionPolicy())
    out = regroup([s1, s2], units, fin, AttributionPolicy(), {1: "那,"})
    assert [s["text"] for s in out] == ["什么苦没受过", "那,灭门之苦呢"]


def test_collapsed_boundary_word_stays_with_previous_speaker() -> None:
    # job_mf0ecd1r: aligner dồn "惊喜" vào 60 ms ở đầu lượt sau; dấu phẩy sau nó cho biết nó kết câu trước
    turns = [SpeakerTurn(8.0, 9.36, "A"), SpeakerTurn(9.36, 10.44, "B"), SpeakerTurn(10.44, 14.0, "A")]
    seg = _seg(1, [_w("不用", 8.18, 8.73), _w("翻译", 8.73, 9.1), _w("就是", 9.1, 9.36),
                   _w("惊喜", 9.36, 9.42), _w("难道", 9.46, 9.83), _w("你", 9.83, 9.99),
                   _w("听不懂", 9.99, 10.34), _w("什么", 10.34, 10.42), _w("叫", 10.42, 10.44),
                   _w("惊喜", 10.44, 10.5), _w("我", 10.52, 10.68), _w("就", 10.68, 10.87)],
               "不用翻译，就是惊喜，难道你听不懂什么叫惊喜？我就")
    texts = [(u.text, u.label) for u in build_units([seg], turns)]
    assert texts == [("不用翻译就是惊喜", "A"), ("难道你听不懂什么叫惊喜", "B"), ("我就", "A")]


def test_normal_short_word_at_turn_change_keeps_its_label() -> None:
    # từ một âm tiết hay từ đủ dài ở chỗ đổi lượt không bị kéo về người trước
    turns = [SpeakerTurn(0.0, 1.0, "A"), SpeakerTurn(1.0, 3.0, "B")]
    seg = _seg(1, [_w("你好", 0.2, 0.9), _w("是", 1.0, 1.05), _w("好的", 1.1, 1.6)], "你好是好的")
    assert [(u.text, u.label) for u in build_units([seg], turns)] == [("你好", "A"), ("是好的", "B")]


def test_one_word_sliver_joins_rest_of_clause() -> None:
    """job_80kb0q0t: lượt của diarizer lệch một từ, "You | coerced the doctor!" là một câu của một người
    (docs/adr/1038). Có dấu câu hoặc khoảng ngừng ở giữa thì vẫn là hai lượt; tiếng Trung không áp."""
    turns = [SpeakerTurn(0.0, 1.1, "A"), SpeakerTurn(1.1, 3.0, "B")]
    words = [_w("You", 0.94, 1.08), _w("coerced", 1.1, 1.4), _w("the", 1.42, 1.5), _w("doctor!", 1.52, 1.7)]
    units = build_units([_seg(1, words, "You coerced the doctor!")], turns)
    assert [(u.text, u.label) for u in units] == [("You coerced the doctor!", "B")]
    words = [_w("No,", 0.94, 1.08), *words[1:]]
    units = build_units([_seg(1, words, "No, coerced the doctor!")], turns)
    assert [u.label for u in units] == ["A", "B"]
    words = [_w("You", 0.7, 0.84), *words[1:]]
    units = build_units([_seg(1, words, "You coerced the doctor!")], turns)
    assert [u.label for u in units] == ["A", "B"]
    zh = _seg(1, [_w("是", 0.94, 1.08), _w("你说", 1.1, 1.6)], "是你说")
    assert [u.label for u in build_units([zh], turns)] == ["A", "B"]
