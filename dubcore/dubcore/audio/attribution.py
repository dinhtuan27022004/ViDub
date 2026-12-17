"""Gán người nói có LLM đọc kịch bản (docs/adr/1017): đơn vị lời, luật hợp nhất, chia lại câu.

Model âm học (diarizer, embedding giọng) đưa chứng cứ; LLM đọc lời thoại theo thời gian để quyết định ở những
chỗ
chứng cứ âm học yếu: lời ngắn ("是", "那"), tiếng cười, tiếng hét, câu đáp một chữ, chỗ đổi lượt trong một
câu.
LLM không nghe được giọng nên không được đè lên chứng cứ âm học mạnh.

1. Đơn vị lời (build_units): mỗi câu asr được chia tại MỌI chỗ đổi nhãn của diarizer theo từng từ (không gộp
   lượt
   ngắn như assign_speakers) và tại khoảng ngừng từ UNIT_PAUSE_S giữa hai từ. Câu không có mốc từ là một đơn
   vị. Từ bị aligner dồn mốc (từ nhiều âm tiết mà dài dưới COLLAPSED_S) nằm ngay chỗ đổi nhãn thì theo nhãn
   từ trước khi có dấu câu ngay sau nó hoặc nó sát từ trước hơn từ sau (job_mf0ecd1r: "就是 | 惊喜，难道…"
   thành "就是惊喜 | 难道…").
2. Chứng cứ âm học (dubcore.audio.speaker_embed, khi có model): độ giống của embedding giọng tới tâm từng
   nhãn,
   biên tin cậy (giống nhất trừ giống nhì), cao độ và giới tính ước lượng. Không có model thì chỉ có nhãn
   diarizer
   và tỉ lệ thời gian đơn vị nằm trong lượt của nhãn đó.
3. LLM (dubcore.translate.attribution) trả cho từng đơn vị: người nói (nhãn có sẵn hoặc NEW), độ tin, lý do,
   không lời hay không, có kết thúc câu không, lời có dấu câu; cặp nhãn nên gộp; lỗi chép đồng âm rõ ràng.
4. Luật hợp nhất (fuse). Mặc định (policy.llm_speaker tắt, docs/adr/1030) người nói là nhãn
   diarizer, LLM chỉ góp không lời, kết câu, dấu câu, lỗi đồng âm; ngoại lệ là chỗ hai người nói chồng
   (crosstalk_decisions, docs/adr/1039). Khi bật llm_speaker:
   - nhãn âm học là nhãn diarizer (đã nghe cả phim); embedding chỉ đo nhãn đó chắc tới đâu: biên = độ giống
     tới
     tâm nhãn của nó trừ độ giống lớn nhất tới tâm nhãn khác;
   - âm học chắc (đơn vị >= strong_min_s, nằm trong lượt của nhãn >= strong_share, biên >= strong_margin khi
     có
     embedding) mà LLM nói khác: giữ âm học, gắn cờ speaker_conflict;
   - âm học yếu: theo LLM khi LLM tin từ min_llm_confidence (speaker_source "llm"), không thì giữ âm học;
   - NEW chỉ nhận khi embedding của đơn vị không giống tâm nào quá new_max_sim; không có embedding thì không
     nhận;
   - gộp hai nhãn chỉ khi LLM đề xuất, cùng giới tính ước lượng, và theo cả hai chiều giọng của nhãn này giống
     tâm nhãn kia từ merge_min_sim và không kém giống tâm của chính nó quá merge_tolerance.
5. Chia lại câu (regroup): câu mới là chuỗi đơn vị liền nhau cùng người nói trong một câu asr, cắt thêm tại
   dấu kết
   câu của LLM khi phần đang gom đã dài từ split_min_s; đơn vị không lời thành câu riêng keep_original (phát
   giọng
   thật của diễn viên nên luôn đúng người, góp ý 24/11/2026). Một đơn vị lẻ ở cuối câu này thuộc về câu sau
   (cùng
   người nói, câu trước chưa kết thúc, cách dưới 0,5 s; đơn vị ngắn dưới 0,5 s như "那," thì dưới 2 s) thì
   được nối
   sang, và ngược lại.

Hàm ở đây thuần Python (venv core); khâu diarize gọi theo thứ tự build_units, (embedding), LLM, fuse, regroup.
"""

from __future__ import annotations

import copy
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from dubcore.audio.words import has_cjk, join_tokens, locate_words
from dubcore.core.crosstalk import Span, near
from dubcore.core.interfaces import SpeakerTurn
from dubcore.translate.nonverbal import BY_LLM, BY_RULE, is_nonverbal

log = logging.getLogger(__name__)

UNIT_PAUSE_S = 0.3
SLIVER_S = 0.25            # mẩu lời ngắn hơn, dính liền lời kề trong cùng mệnh đề: không phải lượt nói riêng
SLIVER_GAP_S = 0.15
COLLAPSED_S = 0.1          # từ nhiều âm tiết dài dưới mức này: aligner không đặt được, dồn vào mép từ sau
NEW_LABEL_PREFIX = "LLMNEW_"
SOURCE_ACOUSTIC, SOURCE_LLM, SOURCE_USER = "acoustic", "llm", "user"


@dataclass(frozen=True)
class AttributionPolicy:
    """stages.diarize.attribute của cấu hình."""

    enabled: bool = True
    strong_margin: float = 0.15
    strong_min_s: float = 1.5
    strong_share: float = 0.9
    new_max_sim: float = 0.45
    merge_min_sim: float = 0.6
    merge_tolerance: float = 0.03
    min_llm_confidence: float = 0.6
    llm_speaker: bool = False      # LLM đổi người nói ở chỗ âm học yếu (ADR 1030: tắt, đo được rất ít lợi)
    llm_crosstalk: bool = True     # ... chỉ ở chỗ nói chồng, hoặc chính giọng cũng nghiêng về LLM (ADR 1039)
    allow_new: bool = True
    split_min_s: float = 4.0
    window: int = 80
    overlap: int = 15

    @classmethod
    def from_cfg(cls, value: Any) -> "AttributionPolicy":
        if value is False or value is None:
            return cls(enabled=False)
        if not isinstance(value, Mapping):
            return cls()
        base = cls()
        kw: dict[str, Any] = {}
        for name in ("strong_margin", "strong_min_s", "strong_share", "new_max_sim", "merge_min_sim",
                     "merge_tolerance", "min_llm_confidence", "split_min_s"):
            if isinstance(value.get(name), (int, float)):
                kw[name] = float(value[name])
        for name in ("window", "overlap"):
            if isinstance(value.get(name), int):
                kw[name] = int(value[name])
        return cls(enabled=bool(value.get("enabled", base.enabled)),
                   llm_speaker=bool(value.get("llm_speaker", base.llm_speaker)),
                   llm_crosstalk=bool(value.get("llm_crosstalk", base.llm_crosstalk)),
                   allow_new=bool(value.get("allow_new", base.allow_new)), **kw)


@dataclass
class Unit:
    """Một đơn vị lời: các từ w0..w1 của câu asr seg_id (hoặc cả câu khi không có mốc từ)."""

    uid: int
    seg_id: int
    w0: int | None
    w1: int | None
    start: float
    end: float
    text: str
    label: str                     # nhãn diarizer chồng nhiều nhất
    share: float                   # phần thời gian của đơn vị nằm trong lượt của nhãn đó
    nonverbal: bool = False        # luật: chỉ có thán từ, tiếng cười
    sims: dict[str, float] | None = None
    gender: str | None = None
    f0: float | None = None
    female_p: float | None = None  # xác suất giọng nữ theo model (dubcore.audio.gender), None khi không có
    crosstalk: bool = False        # chạm vùng hai người nói cùng lúc (docs/adr/1039)

    @property
    def duration(self) -> float:
        return self.end - self.start

    @property
    def acoustic_best(self) -> tuple[str, float | None, float | None]:
        """(nhãn diarizer, độ giống tới tâm nhãn đó, biên = độ giống đó trừ độ giống lớn nhất tới tâm nhãn
        khác).
        Nhãn âm học luôn là nhãn của diarizer (đã nghe cả phim); embedding chỉ đo nhãn đó chắc tới đâu. Không
        có
        embedding thì (nhãn diarizer, None, None)."""
        if not self.sims or self.label not in self.sims:
            return self.label, None, None
        own = self.sims[self.label]
        others = [v for k, v in self.sims.items() if k != self.label]
        return self.label, own, own - (max(others) if others else -1.0)


@dataclass
class Decision:
    """Kết quả của LLM cho một đơn vị (dubcore.translate.attribution.parse_attribution)."""

    speaker: str | None = None     # nhãn có sẵn, "NEW" hoặc None
    confidence: float | None = None
    reason: str | None = None
    nonverbal: bool = False
    sentence_end: bool = False
    text: str | None = None        # lời có dấu câu (chỉ nhận khi bỏ dấu câu ra đúng bằng lời gốc)


@dataclass
class Final:
    speaker: str
    source: str
    confidence: float
    conflict: bool = False
    reason: str | None = None
    nonverbal: bool = False
    nonverbal_by: str | None = None
    sentence_end: bool = False


@dataclass
class LLMResult:
    decisions: dict[int, Decision] = field(default_factory=dict)
    merges: list[tuple[str, str]] = field(default_factory=list)
    corrections: list[dict[str, Any]] = field(default_factory=list)
    cast: dict[str, dict[str, Any]] = field(default_factory=dict)


# ---- 1. đơn vị lời ----

def _turn_overlap(a: float, b: float, turns: Sequence[SpeakerTurn]) -> dict[str, float]:
    acc: dict[str, float] = {}
    for t in turns:
        ov = min(b, float(t.end)) - max(a, float(t.start))
        if ov > 0:
            acc[str(t.label)] = acc.get(str(t.label), 0.0) + ov
    return acc


def _label_at(a: float, b: float, turns: Sequence[SpeakerTurn]) -> tuple[str, float]:
    """(nhãn chồng nhiều nhất, tỉ lệ chồng); không chồng lượt nào thì lượt gần nhất với tỉ lệ 0."""
    acc = _turn_overlap(a, b, turns)
    if acc:
        lab, ov = max(acc.items(), key=lambda kv: kv[1])
        return lab, min(1.0, ov / max(1e-6, b - a))
    if not turns:
        return "SPEAKER_00", 0.0
    near = min(turns, key=lambda t: (max(float(t.start) - b, a - float(t.end), 0.0), float(t.start)))
    return str(near.label), 0.0


_CLAUSE_END = set("，。！？、；：,.!?;:…")


def _fix_collapsed(text: str, words: Sequence[Mapping[str, Any]], labels: list[str], cjk: bool) -> None:
    """Từ bị dồn mốc ở chỗ đổi nhãn (xem đầu module) lấy nhãn của từ trước; sửa labels tại chỗ."""
    tokens = [str(w.get("w") or "").strip() for w in words]
    spans = locate_words(text, tokens)
    for k in range(1, len(words)):
        if labels[k] == labels[k - 1]:
            continue
        a, b = float(words[k]["start"]), float(words[k]["end"])
        if b - a >= COLLAPSED_S or len(tokens[k]) < (2 if cjk else 4):
            continue
        sp = spans[k]
        punct_after = sp is not None and text[sp[1]:sp[1] + 1] in _CLAUSE_END
        gap_prev = a - float(words[k - 1]["end"])
        gap_next = float(words[k + 1]["start"]) - b if k + 1 < len(words) else float("inf")
        if punct_after or gap_prev <= gap_next:
            labels[k] = labels[k - 1]


def _fix_slivers(text: str, words: Sequence[Mapping[str, Any]], labels: list[str]) -> None:
    """Mẩu lời dưới SLIVER_S mang nhãn khác mà dính liền (cách dưới SLIVER_GAP_S, không dấu câu ở giữa)
    một đoạn dài hơn thì lấy nhãn đoạn đó: mốc lượt của diarizer lệch một từ, không phải đổi người nói ("You |
    coerced the doctor!", docs/adr/1038). Dính cả hai bên thì theo bên dài hơn; sửa labels tại chỗ."""
    spans = locate_words(text, [str(w.get("w") or "").strip() for w in words])
    runs: list[list[int]] = []
    for k in range(len(words)):
        if runs and labels[k] == labels[runs[-1][-1]]:
            runs[-1].append(k)
        else:
            runs.append([k])

    def length(run: list[int]) -> float:
        return float(words[run[-1]]["end"]) - float(words[run[0]]["start"])

    def joined(left: int, right: int) -> bool:
        sp, nxt = spans[left], spans[right]
        if sp is None or nxt is None or any(ch in _CLAUSE_END for ch in text[max(0, sp[1] - 1):nxt[0]]):
            return False
        return float(words[right]["start"]) - float(words[left]["end"]) < SLIVER_GAP_S

    for i, run in enumerate(runs):
        if length(run) >= SLIVER_S:
            continue
        near = [other for other, ok in (
            (runs[i - 1], i > 0 and joined(runs[i - 1][-1], run[0])),
            (runs[i + 1] if i + 1 < len(runs) else [], i + 1 < len(runs) and joined(run[-1], runs[i + 1][0])),
        ) if ok and length(other) >= SLIVER_S]
        if near:
            label = labels[max(near, key=length)[0]]
            for k in run:
                labels[k] = label


def _clause_breaks(text: str, words: Sequence[Mapping[str, Any]], overlaps: Sequence[Span]) -> set[int]:
    """Chỉ số từ mở đầu một mệnh đề mới (sau dấu câu) mà từ trước hoặc sau nó nằm trong vùng chồng lời.
    Whisper chép
    lời hai người nói cùng lúc thành một câu ("Your Honor, you doctored the logbook!"): dấu câu là chỗ có
    thể đổi người, dù diarizer chỉ thấy một nhãn (docs/adr/1039)."""
    if not overlaps or len(words) < 2:
        return set()
    spans = locate_words(text, [str(w.get("w") or "").strip() for w in words])
    out: set[int] = set()
    for k in range(1, len(words)):
        sp, nxt = spans[k - 1], spans[k]
        if sp is None or nxt is None or not any(c in _CLAUSE_END for c in text[max(0, sp[1] - 1):nxt[0]]):
            continue
        if near(float(words[k - 1]["start"]), float(words[k]["end"]), overlaps, 0.0):
            out.add(k)
    return out


def build_units(segments: Sequence[Mapping[str, Any]], turns: Sequence[SpeakerTurn],
                pause: float = UNIT_PAUSE_S, overlaps: Sequence[Span] = ()) -> list[Unit]:
    """Đơn vị lời của mọi câu (xem đầu module), theo thời gian. overlaps: vùng hai người nói cùng lúc; ở
    đó câu được chia thêm tại dấu câu và đơn vị mang cờ crosstalk (docs/adr/1039)."""
    units: list[Unit] = []
    ordered = sorted(segments, key=lambda s: (float(s["start"]), int(s["id"])))
    for seg in ordered:
        sid = int(seg["id"])
        text = str(seg.get("text") or "")
        cjk = has_cjk(text)
        words = [(i, w) for i, w in enumerate(seg.get("words") or [])
                 if isinstance(w, Mapping) and isinstance(w.get("start"), (int, float))
                 and isinstance(w.get("end"), (int, float))]
        if not words:
            lab, share = _label_at(float(seg["start"]), float(seg["end"]), turns)
            units.append(Unit(len(units), sid, None, None, float(seg["start"]), float(seg["end"]), text, lab,
                              share, is_nonverbal(text),
                              crosstalk=bool(near(float(seg["start"]), float(seg["end"]), overlaps))))
            continue
        labels = [_label_at(float(w["start"]), max(float(w["end"]), float(w["start"]) + 0.01), turns)[0]
                  for _i, w in words]
        _fix_collapsed(text, [w for _i, w in words], labels, cjk)
        if not cjk:      # tiếng Trung hay thiếu dấu câu và "是", "好" là câu đáp thật
            _fix_slivers(text, [w for _i, w in words], labels)
        breaks = _clause_breaks(text, [w for _i, w in words], overlaps)
        groups: list[list[int]] = []          # chỉ số trong `words`
        for k, (_i, w) in enumerate(words):
            if groups:
                prev_w = words[groups[-1][-1]][1]
                same = labels[k] == labels[groups[-1][-1]]
                if same and k not in breaks and float(w["start"]) - float(prev_w["end"]) < pause:
                    groups[-1].append(k)
                    continue
            groups.append([k])
        for g in groups:
            i0, i1 = words[g[0]][0], words[g[-1]][0]
            a, b = float(words[g[0]][1]["start"]), float(words[g[-1]][1]["end"])
            b = max(b, a + 0.01)
            utext = join_tokens([str(words[k][1].get("w") or "") for k in g], cjk)
            share = min(1.0, _turn_overlap(a, b, turns).get(labels[g[0]], 0.0) / (b - a))
            units.append(Unit(len(units), sid, i0, i1, a, b, utext, labels[g[0]], share, is_nonverbal(utext),
                              crosstalk=bool(near(a, b, overlaps))))
    return units


# ---- 4. hợp nhất ----

def _strong(u: Unit, policy: AttributionPolicy) -> bool:
    """Nhãn diarizer của đơn vị chắc: đủ dài, nằm trọn trong lượt của nhãn, và (khi có embedding) giọng giống
    tâm nhãn đó hơn hẳn tâm nhãn khác."""
    if u.duration < policy.strong_min_s or u.nonverbal or u.share < policy.strong_share:
        return False
    _lab, _sim, margin = u.acoustic_best
    return margin is None or margin >= policy.strong_margin


def centroid_sims(units: Sequence[Unit]) -> dict[tuple[str, str], float]:
    """Trung bình độ giống của các đơn vị nhãn A tới tâm nhãn B, với mọi cặp (A, B) kể cả A = B (tâm của chính
    nó tính kiểu bỏ-một-ra), để so "A giống B" với "A giống chính A"."""
    acc: dict[tuple[str, str], list[float]] = {}
    for u in units:
        if not u.sims:
            continue
        for other, sim in u.sims.items():
            acc.setdefault((u.label, other), []).append(sim)
    return {k: sum(v) / len(v) for k, v in acc.items() if v}


def accepted_merges(units: Sequence[Unit], proposals: Sequence[tuple[str, str]],
                    policy: AttributionPolicy) -> dict[str, str]:
    """{nhãn bị gộp: nhãn giữ} cho các cặp LLM đề xuất mà âm học đồng ý (xem đầu module)."""
    sims = centroid_sims(units)
    gender: dict[str, dict[str, int]] = {}
    for u in units:
        if u.gender:
            gender.setdefault(u.label, {}).setdefault(u.gender, 0)
            gender[u.label][u.gender] += 1
    total: dict[str, float] = {}
    for u in units:
        total[u.label] = total.get(u.label, 0.0) + u.duration

    def main_gender(lab: str) -> str | None:
        g = gender.get(lab)
        return max(g.items(), key=lambda kv: kv[1])[0] if g else None

    out: dict[str, str] = {}
    for a, b in proposals:
        if a == b or a not in total or b not in total:
            continue
        # cả hai chiều: giọng của A giống tâm B gần bằng giống tâm của chính A (và ngược lại)
        ok = True
        for x, y in ((a, b), (b, a)):
            cross, own = sims.get((x, y)), sims.get((x, x))
            if cross is None or cross < policy.merge_min_sim or \
                    (own is not None and cross < own - policy.merge_tolerance):
                ok = False
        if not ok:
            continue
        if main_gender(a) and main_gender(b) and main_gender(a) != main_gender(b):
            continue
        keep, drop = (a, b) if total[a] >= total[b] else (b, a)
        while keep in out:
            keep = out[keep]
        if drop != keep:
            out[drop] = keep
    return out


CROSSTALK_VOTE_CONF = 0.9      # ngoài vùng chồng lời LLM phải tin từ mức này mới được xét
PHANTOM_MAX_S = 1.0            # nhãn diarizer chỉ có chừng này giây lời và không đủ dài để nghe giọng


def crosstalk_decisions(units: Sequence[Unit], llm: LLMResult) -> dict[int, Decision]:
    """Quyết định người nói của LLM được dùng khi llm_speaker tắt (docs/adr/1039): chỉ nhãn có sẵn (không
    NEW), ở

    - đơn vị chạm vùng hai người nói cùng lúc: tiếng ở đó là hỗn hợp hai giọng, nhãn diarizer và embedding đều
      không đáng tin, còn mạch hội thoại ("Damn it, Kaffee!" không phải Kaffee nói) thì rõ;
    - đơn vị mà chính embedding giống nhãn LLM chọn hơn nhãn diarizer, và LLM tin từ 0,9 (hai phiếu trên ba);
    - đơn vị của nhãn "ma": cả phim chỉ có dưới PHANTOM_MAX_S giây, không đơn vị nào đủ dài để nghe
      giọng, và LLM tin từ 0,9."""
    total: dict[str, float] = {}
    heard: set[str] = set()
    for u in units:
        total[u.label] = total.get(u.label, 0.0) + u.duration
        if u.sims or u.f0:
            heard.add(u.label)
    out: dict[int, Decision] = {}
    for u in units:
        d = llm.decisions.get(u.uid)
        if d is None or not d.speaker or d.speaker == "NEW" or d.speaker not in total:
            continue
        sure = isinstance(d.confidence, (int, float)) and float(d.confidence) >= CROSSTALK_VOTE_CONF
        sims = u.sims or {}
        agrees = d.speaker in sims and u.label in sims and sims[d.speaker] > sims[u.label]
        phantom = u.label not in heard and total[u.label] < PHANTOM_MAX_S
        if u.crosstalk or (sure and (agrees or phantom)):
            out[u.uid] = d
    return out


def fuse(units: Sequence[Unit], llm: LLMResult | None, policy: AttributionPolicy) -> dict[int, Final]:
    """Người nói cuối cùng của từng đơn vị (xem đầu module). policy.llm_speaker tắt (mặc định, ADR 1030):
    người nói là nhãn diarizer, bỏ qua NEW và cặp gộp của LLM, vẫn nhận không lời, kết câu; riêng chỗ hai
    người nói chồng (crosstalk_decisions, policy.llm_crosstalk) thì xét người nói của LLM."""
    if not policy.llm_speaker and llm is not None:
        allowed = crosstalk_decisions(units, llm) if policy.llm_crosstalk else {}
        kept = {uid: allowed.get(uid) or Decision(nonverbal=d.nonverbal, sentence_end=d.sentence_end,
                                                        text=d.text)
                for uid, d in llm.decisions.items()}
        llm = LLMResult(decisions=kept, corrections=llm.corrections, cast=llm.cast)
    merges = accepted_merges(units, llm.merges, policy) if llm is not None else {}

    def canon(lab: str) -> str:
        seen = set()
        while lab in merges and lab not in seen:
            seen.add(lab)
            lab = merges[lab]
        return lab

    labels = {u.label for u in units}
    new_count = 0
    out: dict[int, Final] = {}
    for u in units:
        _lab, _sim, margin = u.acoustic_best
        acoustic = canon(u.label)
        dec = llm.decisions.get(u.uid) if llm is not None else None
        rule_nv = u.nonverbal
        llm_nv = bool(dec and dec.nonverbal)
        nv = rule_nv or llm_nv
        nv_by = BY_RULE if rule_nv else (BY_LLM if llm_nv else None)
        a_conf = min(1.0, max(0.05, 0.4 + 0.5 * u.share + (float(margin) if margin is not None else 0.0)))
        if dec is None or not dec.speaker:
            out[u.uid] = Final(acoustic, SOURCE_ACOUSTIC, round(a_conf, 3), nonverbal=nv, nonverbal_by=nv_by,
                               sentence_end=bool(dec and dec.sentence_end))
            continue
        want = dec.speaker
        if want == "NEW":
            ok = policy.allow_new and u.sims and max(u.sims.values()) < policy.new_max_sim
            if not ok:
                out[u.uid] = Final(acoustic, SOURCE_ACOUSTIC, round(a_conf, 3), conflict=True,
                                   reason=dec.reason, nonverbal=nv, nonverbal_by=nv_by,
                                   sentence_end=dec.sentence_end)
                continue
            new_count += 1
            want = f"{NEW_LABEL_PREFIX}{new_count}"
        elif want not in labels:
            out[u.uid] = Final(acoustic, SOURCE_ACOUSTIC, round(a_conf, 3), nonverbal=nv, nonverbal_by=nv_by,
                               sentence_end=dec.sentence_end)
            continue
        else:
            want = canon(want)
        l_conf = float(dec.confidence) if isinstance(dec.confidence, (int, float)) else 0.6
        if want != acoustic and l_conf < policy.min_llm_confidence:
            # LLM không chắc: giữ âm học
            out[u.uid] = Final(acoustic, SOURCE_ACOUSTIC, round(a_conf, 3), nonverbal=nv, nonverbal_by=nv_by,
                               sentence_end=dec.sentence_end)
            continue
        if want == acoustic:
            out[u.uid] = Final(acoustic, SOURCE_ACOUSTIC, round(max(a_conf, l_conf), 3), reason=dec.reason,
                               nonverbal=nv, nonverbal_by=nv_by, sentence_end=dec.sentence_end)
        elif _strong(u, policy):
            out[u.uid] = Final(acoustic, SOURCE_ACOUSTIC, round(a_conf, 3), conflict=True, reason=dec.reason,
                               nonverbal=nv, nonverbal_by=nv_by, sentence_end=dec.sentence_end)
        else:
            out[u.uid] = Final(want, SOURCE_LLM, round(l_conf, 3), reason=dec.reason, nonverbal=nv,
                               nonverbal_by=nv_by, sentence_end=dec.sentence_end)
    return out


# ---- 5. chia lại câu ----

_ASR_KEYS = ("id", "start", "end", "text", "words", "asr_confidence")
JOIN_GAP_S = 0.5           # nối đơn vị lẻ sang câu kề cùng người nói khi cách dưới chừng này
JOIN_LONE_GAP_S = 2.0      # ... đơn vị rất ngắn (dưới JOIN_LONE_S, như "那,") thì cho cách tới chừng này
JOIN_LONE_S = 0.5


def _piece(seg: Mapping[str, Any], units: Sequence[Unit], fin: Mapping[int, Final],
           texts: Mapping[int, str]) -> dict[str, Any]:
    part: dict[str, Any] = {k: copy.deepcopy(seg[k]) for k in _ASR_KEYS if k in seg}
    flags = seg.get("flags")
    if isinstance(flags, Mapping) and "low_confidence" in flags:
        part["flags"] = {"low_confidence": bool(flags["low_confidence"])}
    words = seg.get("words") or []
    w0 = units[0].w0
    w1 = units[-1].w1
    if w0 is not None and w1 is not None:
        part["words"] = [copy.deepcopy(dict(w)) for w in words[w0:w1 + 1]]
    part["start"] = round(min(u.start for u in units), 2)
    part["end"] = round(max(u.end for u in units), 2)
    if part["end"] <= part["start"]:
        part["end"] = round(part["start"] + 0.01, 2)
    cjk = has_cjk(str(seg.get("text") or ""))
    part["text"] = ("" if cjk else " ").join(texts.get(u.uid) or u.text for u in units).strip()
    f = [fin[u.uid] for u in units]
    part["speaker_raw"] = f[0].speaker
    part["speaker_source"] = SOURCE_LLM if any(x.source == SOURCE_LLM for x in f) else SOURCE_ACOUSTIC
    part["speaker_confidence"] = round(min(x.confidence for x in f), 3)
    part["speaker_conflict"] = any(x.conflict for x in f)
    reasons = [x.reason for x in f if x.reason and (x.source == SOURCE_LLM or x.conflict)]
    part["speaker_reason"] = reasons[0][:200] if reasons else None
    if all(x.nonverbal for x in f):
        part["keep_original"] = True
        part["keep_original_by"] = BY_RULE if any(x.nonverbal_by == BY_RULE for x in f) else BY_LLM
    return part


_CONTINUES = re.compile(r"[,，、;；:：—–-]\s*$")


def _continues(text: str | None) -> bool:
    return bool(text) and bool(_CONTINUES.search(str(text)))


def regroup(segments: Sequence[Mapping[str, Any]], units: Sequence[Unit], fin: Mapping[int, Final],
            policy: AttributionPolicy, texts: Mapping[int, str] | None = None) -> list[dict[str, Any]]:
    """Câu mới theo đơn vị đã gán người nói (xem đầu module). Phần đầu của một câu asr giữ id cũ, phần sau
    nhận
    id mới (lớn nhất + 1) như assign_speakers; câu chỉ còn đơn vị bị nối sang câu khác thì biến mất. Mỗi câu
    có
    speaker_raw (nhãn thô để đánh SPK_n), speaker_source, speaker_confidence, speaker_conflict,
    speaker_reason."""
    texts = texts or {}
    by_seg: dict[int, list[Unit]] = {}
    for u in units:
        by_seg.setdefault(u.seg_id, []).append(u)
    ordered = sorted(segments, key=lambda s: (float(s["start"]), int(s["id"])))
    # Gom thành nhóm đơn vị: đổi người nói, đơn vị không lời, hoặc dấu kết câu khi nhóm đã đủ dài.
    groups: list[tuple[Mapping[str, Any], list[Unit]]] = []
    for seg in ordered:
        us = sorted(by_seg.get(int(seg["id"]), []), key=lambda u: u.start)
        cur: list[Unit] = []
        for u in us:
            f = fin[u.uid]
            if cur:
                prev = fin[cur[-1].uid]
                long_enough = cur[-1].end - cur[0].start >= policy.split_min_s
                if (f.speaker != prev.speaker or f.nonverbal != prev.nonverbal
                        or (prev.sentence_end and long_enough)):
                    groups.append((seg, cur))
                    cur = []
            cur.append(u)
        if cur:
            groups.append((seg, cur))
    # Nối đơn vị lẻ sang câu kề cùng người nói (vd "厨房" cuối câu này là đầu câu sau).
    k = 0
    while k + 1 < len(groups):
        (s1, g1), (s2, g2) = groups[k], groups[k + 1]
        f1, f2 = fin[g1[-1].uid], fin[g2[0].uid]
        same_speaker = f1.speaker == f2.speaker and not f1.nonverbal and not f2.nonverbal
        gap = g2[0].start - g1[-1].end
        lone = (len(g1) == 1 and g1[0].duration < JOIN_LONE_S) or \
            (len(g2) == 1 and g2[0].duration < JOIN_LONE_S)
        limit = JOIN_LONE_GAP_S if lone else JOIN_GAP_S
        # LLM hay đánh "kết câu" cho từ lẻ; dấu phẩy trong lời có dấu câu của nó cho biết câu còn tiếp
        ended = f1.sentence_end and not _continues(texts.get(g1[-1].uid))
        if int(s1["id"]) != int(s2["id"]) and same_speaker and gap < limit and not ended:
            single1 = len(g1) == 1 and any(int(s["id"]) == int(s1["id"]) for s, g in groups[:k]) and \
                g1[0].duration < 1.0
            single2 = len(g2) == 1 and any(int(s["id"]) == int(s2["id"]) for s, g in groups[k + 2:]) and \
                g2[0].duration < 1.0
            if single1:          # đơn vị lẻ ở cuối câu trước: đưa sang đầu câu sau
                groups[k + 1] = (s2, [*g1, *g2])
                del groups[k]
                continue
            if single2:          # đơn vị lẻ ở đầu câu sau: đưa về cuối câu trước
                groups[k] = (s1, [*g1, *g2])
                del groups[k + 1]
                continue
        k += 1
    used: set[int] = set()
    next_id = max((int(s["id"]) for s in segments), default=0) + 1
    out: list[dict[str, Any]] = []
    for seg, g in groups:
        home = seg
        # Nhóm mượn đơn vị từ câu khác: lấy câu chứa phần lớn đơn vị làm gốc (mốc, words).
        owners: dict[int, int] = {}
        for u in g:
            owners[u.seg_id] = owners.get(u.seg_id, 0) + 1
        if len(owners) > 1:
            out.append(_cross_piece(segments, g, fin, texts, used, next_id))
            if out[-1]["id"] >= next_id:
                next_id = out[-1]["id"] + 1
            continue
        piece = _piece(home, g, fin, texts)
        sid = int(home["id"])
        if sid in used:
            piece["id"] = next_id
            next_id += 1
        else:
            piece["id"] = sid
            used.add(sid)
        out.append(piece)
    out.sort(key=lambda s: (float(s["start"]), int(s["id"])))
    return out


def _cross_piece(segments: Sequence[Mapping[str, Any]], g: Sequence[Unit], fin: Mapping[int, Final],
                 texts: Mapping[int, str], used: set[int], next_id: int) -> dict[str, Any]:
    """Câu ghép từ đơn vị của hai câu asr kề nhau: words, lời ghép theo thứ tự; id của câu góp nhiều thời gian
    nói hơn (khi chưa dùng) hoặc id mới."""
    by_id = {int(s["id"]): s for s in segments}
    spoken: dict[int, float] = {}
    for u in g:
        spoken[u.seg_id] = spoken.get(u.seg_id, 0.0) + u.duration
    main = max(spoken.items(), key=lambda kv: (kv[1], -kv[0]))[0]
    seg = by_id[main]
    part = _piece(seg, [u for u in g if u.seg_id == main], fin, texts)
    words: list[dict[str, Any]] = []
    text_parts: list[str] = []
    cjk = has_cjk(str(seg.get("text") or ""))
    for u in g:
        src = by_id[u.seg_id]
        if u.w0 is not None and u.w1 is not None:
            words += [copy.deepcopy(dict(w)) for w in (src.get("words") or [])[u.w0:u.w1 + 1]]
        text_parts.append(texts.get(u.uid) or u.text)
    part["words"] = words
    part["text"] = ("" if cjk else " ").join(text_parts).strip()
    part["start"] = round(min(u.start for u in g), 2)
    part["end"] = round(max(u.end for u in g), 2)
    f = [fin[u.uid] for u in g]
    part["speaker_source"] = SOURCE_LLM if any(x.source == SOURCE_LLM for x in f) else SOURCE_ACOUSTIC
    part["speaker_confidence"] = round(min(x.confidence for x in f), 3)
    part["speaker_conflict"] = any(x.conflict for x in f)
    if main in used:
        part["id"] = next_id
    else:
        part["id"] = main
        used.add(main)
    return part


def punctuated_text(original: str, candidate: Any) -> str | None:
    """Lời có dấu câu của LLM chỉ được nhận khi bỏ dấu câu và khoảng trắng ra thì đúng bằng lời gốc."""
    if not isinstance(candidate, str) or not candidate.strip():
        return None

    def bare(t: str) -> str:
        return re.sub(r"[\W_]+", "", t, flags=re.UNICODE).lower()

    return candidate.strip() if bare(candidate) == bare(original) and bare(original) else None


__all__ = ["AttributionPolicy", "Decision", "Final", "LLMResult", "NEW_LABEL_PREFIX", "SOURCE_ACOUSTIC",
           "SOURCE_LLM", "SOURCE_USER", "Unit", "accepted_merges", "build_units", "centroid_sims",
           "crosstalk_decisions", "fuse",
           "punctuated_text", "regroup"]
