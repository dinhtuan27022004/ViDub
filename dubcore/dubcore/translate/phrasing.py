"""Chia câu dịch tiếng Việt thành các phần ứng với cụm lời của câu gốc (vi_phrases, docs/adr/1016).

Diễn viên ngừng nhiều lần trong một câu (dubcore.core.timing.phrases). Để giọng Việt ngừng theo, khâu
translate
ghi segments[].vi_phrases: danh sách đoạn của câu Việt (nối bằng một dấu cách đúng bằng vi), mỗi đoạn ứng với
một cụm gốc. Khâu tts đọc cả câu một lần (ranh giới cụm thành dấu phẩy) rồi cắt file theo các đoạn này; khâu
mix
đặt từng mảnh tại chỗ cụm gốc bắt đầu.

    phrase_item(seg, phrases)          PhraseItem (id, các cụm gốc, độ dài cụm, câu Việt) hoặc None
    split_by_weights(vi, weights)      chia theo tỉ lệ thời lượng các cụm, ưu tiên chỗ có dấu câu (luật lùi)
    align_messages(items, src_lang)    prompt cho LLM chèn dấu ｜ vào câu Việt
    parse_alignment(text, items)       đọc câu trả lời: chỉ nhận khi bỏ dấu ｜ ra đúng bằng câu Việt
    valid_parts(vi, parts, k)          vi_phrases còn khớp vi và số cụm
    assign_vi_phrases(translator, segs, src_lang)   {id: [đoạn, ...]} cho các câu có từ hai cụm

Câu chỉ có một cụm không có vi_phrases. LLM chỉ được chèn dấu, không được đổi chữ; trả sai thì dùng luật lùi.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from dubcore.audio.words import has_cjk, join_tokens
from dubcore.core.timing import Phrase, phrases
from dubcore.translate.budget import count_syllables
from dubcore.translate.prompts import Message, extract_json, lang_name

log = logging.getLogger(__name__)

MARK = "｜"
_MARKS = re.compile(r"\s*[｜|]\s*")
_END_PUNCT = re.compile(r"[.!?…]+[\"'”’»)]*$")
_MID_PUNCT = re.compile(r"[,;:—–-]+[\"'”’»)]*$")
ALIGN_BATCH = 15
PUNCT_BONUS_END = 0.2         # điểm thưởng (theo phần âm tiết của cả câu) khi cắt ngay sau dấu kết câu
PUNCT_BONUS_MID = 0.15        # ... sau dấu phẩy, chấm phẩy, gạch


@dataclass(frozen=True)
class PhraseItem:
    id: int
    source: list[str]          # lời gốc của từng cụm
    durations: list[float]     # giây của từng cụm
    vi: str

    @property
    def k(self) -> int:
        return len(self.source)


def _norm_ws(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", str(text or "")).split())


def phrase_item(seg: Mapping[str, Any], found: Sequence[Phrase] | None = None) -> PhraseItem | None:
    """PhraseItem của câu có lời Việt và ít nhất hai cụm; không thì None."""
    vi = seg.get("vi")
    if seg.get("keep_original") or not isinstance(vi, str) or not vi.strip():
        return None
    found = list(phrases(seg) if found is None else found)
    if len(found) < 2:
        return None
    words = seg.get("words") or []
    tokens = [str(w.get("w") or "") if isinstance(w, Mapping) else "" for w in words]
    cjk = has_cjk(str(seg.get("text") or ""))
    source = [join_tokens(tokens[p.w0:p.w1 + 1], cjk) for p in found]
    return PhraseItem(id=int(seg["id"]), source=source, durations=[p.duration for p in found],
                      vi=_norm_ws(vi))


def valid_parts(vi: str | None, parts: Any, k: int) -> bool:
    """parts là k đoạn không rỗng mà nối bằng dấu cách đúng bằng vi (bỏ qua khoảng trắng thừa)."""
    if not isinstance(parts, list) or len(parts) != k or k < 2:
        return False
    if any(not isinstance(p, str) or not p.strip() for p in parts):
        return False
    return _norm_ws(" ".join(parts)) == _norm_ws(str(vi or ""))


def split_by_weights(vi: str, weights: Sequence[float]) -> list[str] | None:
    """Chia câu Việt thành len(weights) đoạn tại ranh giới từ sao cho số âm tiết mỗi đoạn gần tỉ lệ weights,
    ưu tiên cắt ngay sau dấu câu. Ít từ hơn số đoạn thì None."""
    tokens = _norm_ws(vi).split(" ")
    k = len(weights)
    n = len(tokens)
    if k < 2 or n < k:
        return None
    syl = [max(1, count_syllables(t)) for t in tokens]
    cum = [0]
    for s in syl:
        cum.append(cum[-1] + s)
    total = float(cum[-1])
    wsum = float(sum(max(0.0, w) for w in weights)) or float(k)
    targets = []
    acc = 0.0
    for w in weights[:-1]:
        acc += max(0.0, w) if sum(weights) > 0 else 1.0
        targets.append(total * acc / wsum)

    def cost(j: int, i: int) -> float:
        """Cắt ranh giới j sau token thứ i (i token đứng trước)."""
        c = abs(cum[i] - targets[j]) / total
        prev = tokens[i - 1]
        if _END_PUNCT.search(prev):
            c -= PUNCT_BONUS_END
        elif _MID_PUNCT.search(prev):
            c -= PUNCT_BONUS_MID
        return c

    inf = float("inf")
    # dp[j][i]: chi phí tốt nhất khi ranh giới j đặt sau token i (1 <= i <= n-1), ranh giới tăng dần
    dp = [[inf] * (n + 1) for _ in range(k - 1)]
    back = [[-1] * (n + 1) for _ in range(k - 1)]
    for i in range(1, n - (k - 2)):
        dp[0][i] = cost(0, i)
    for j in range(1, k - 1):
        for i in range(j + 1, n - (k - 2 - j)):
            best, arg = inf, -1
            for p in range(j, i):
                if dp[j - 1][p] < best:
                    best, arg = dp[j - 1][p], p
            if arg >= 0:
                dp[j][i] = best + cost(j, i)
                back[j][i] = arg
    last = min(range(1, n), key=lambda i: dp[k - 2][i])
    if dp[k - 2][last] == inf:
        return None
    cuts = [last]
    for j in range(k - 2, 0, -1):
        cuts.append(back[j][cuts[-1]])
    cuts = sorted(cuts)
    bounds = [0, *cuts, n]
    return [" ".join(tokens[bounds[t]:bounds[t + 1]]) for t in range(k)]


def align_messages(items: Sequence[PhraseItem], src_lang: str) -> list[Message]:
    lang = lang_name(src_lang)
    rules = (
        "Bạn là biên tập viên lồng tiếng. Mỗi câu thoại dưới đây có lời gốc "
        f"({lang}) đã được chia sẵn thành các cụm bằng dấu {MARK} tại những chỗ diễn viên ngừng nói "
        "(kèm thời "
        "lượng từng cụm), và câu lồng tiếng tiếng Việt tương ứng.\n"
        f"Nhiệm vụ: chèn dấu {MARK} vào câu tiếng Việt để chia nó thành ĐÚNG bằng số cụm của lời gốc, "
        "phần thứ k "
        "nói ý của cụm gốc thứ k, theo thứ tự. Giọng Việt sẽ ngừng đúng ở các dấu đó, nên hãy cắt ở chỗ tự "
        "nhiên để ngừng (giữa hai ý, sau dấu câu), không cắt giữa một từ ghép hay một cụm danh từ.\n"
        "Quy tắc:\n"
        f"1. Không thêm, bỏ hay đổi bất kỳ chữ hay dấu câu nào của câu tiếng Việt; chỉ chèn dấu {MARK}.\n"
        "2. Mỗi phần có ít nhất một từ.\n"
        "3. Nếu ý của câu Việt không theo cùng thứ tự với lời gốc, chia sao cho độ dài các phần gần tỉ lệ "
        "thời lượng các cụm.\n"
        f"Trả về đúng một đối tượng JSON {{\"<id>\": \"câu tiếng Việt có dấu {MARK}\"}} cho mọi câu, "
        "không thêm "
        "chữ nào khác.\n"
    )
    lines = [rules, "Các câu:"]
    for it in items:
        src = f" {MARK} ".join(f"{s} ({d:.1f}s)" for s, d in zip(it.source, it.durations))
        lines.append(f"[{it.id}] Gốc, {it.k} cụm: {src}")
        lines.append(f"[{it.id}] Việt: {it.vi}")
    return [{"role": "user", "content": "\n".join(lines)}]


def parse_alignment(text: str, items: Sequence[PhraseItem]) -> dict[int, list[str]]:
    """{id: các phần} cho các câu LLM chia đúng (đủ số phần, không đổi chữ)."""
    data = extract_json(text)
    if not isinstance(data, Mapping):
        return {}
    by_id = {it.id: it for it in items}
    out: dict[int, list[str]] = {}
    for key, value in data.items():
        m = re.search(r"\d+", str(key))
        if m is None or not isinstance(value, str):
            continue
        it = by_id.get(int(m.group(0)))
        if it is None:
            continue
        parts = [p.strip() for p in _MARKS.split(value.strip()) if p.strip()]
        if valid_parts(it.vi, parts, it.k):
            out[it.id] = parts
    return out


def assign_vi_phrases(translator: Any, segments: Sequence[Mapping[str, Any]], src_lang: str) -> \
        dict[int, list[str] | None]:
    """vi_phrases mới cho mọi câu: câu có từ hai cụm nhận danh sách đoạn (giữ bản cũ còn khớp; adapter có
    align_phrases thì hỏi LLM, câu LLM chia sai dùng split_by_weights); câu khác nhận None (xoá)."""
    out: dict[int, list[str] | None] = {}
    todo: list[PhraseItem] = []
    for seg in segments:
        sid = int(seg["id"])
        it = phrase_item(seg)
        if it is None:
            out[sid] = None
            continue
        prev = seg.get("vi_phrases")
        if valid_parts(it.vi, prev, it.k):
            out[sid] = list(prev)
            continue
        todo.append(it)
    got: dict[int, list[str]] = {}
    align = getattr(translator, "align_phrases", None)
    if todo and callable(align):
        try:
            got = align(todo, src_lang)
        except Exception as e:   # LLM lỗi không chặn khâu: dùng luật lùi
            log.warning("chia cụm câu Việt bằng LLM lỗi (%s), chia theo tỉ lệ thời lượng", e)
            got = {}
    fallback = 0
    for it in todo:
        parts = got.get(it.id)
        if parts is None or not valid_parts(it.vi, parts, it.k):
            parts = split_by_weights(it.vi, it.durations)
            fallback += 1
        out[it.id] = parts
    if todo:
        log.info("chia cụm câu Việt: %d câu nhiều cụm, LLM chia %d, chia theo tỉ lệ %d", len(todo),
                 len(todo) - fallback, fallback)
    return out


__all__ = ["ALIGN_BATCH", "MARK", "PhraseItem", "align_messages", "assign_vi_phrases", "parse_alignment",
           "phrase_item", "split_by_weights", "valid_parts"]
