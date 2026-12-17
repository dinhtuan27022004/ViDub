"""Prompt và đọc câu trả lời của LLM gán người nói (docs/adr/1017; thuật toán ở dubcore.audio.attribution).

    ask_attribution(chat, units, src_lang, window, overlap) -> LLMResult

LLM nhận các đơn vị lời theo thời gian, mỗi đơn vị kèm nhãn của model nghe giọng (đổi thành P1, P2… theo tổng
thời gian nói để nhãn thô của diarizer không lọt vào prompt), mức chắc của nhãn ("chắc" / "yếu") và giới tính
ước lượng từ cao độ. Phim dài chạy theo cửa sổ `window` đơn vị chồng `overlap`; đơn vị nằm trong hai cửa sổ
lấy
quyết định của cửa sổ mà nó nằm xa mép hơn.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Callable, Mapping, Sequence

from dubcore.audio.attribution import Decision, LLMResult, Unit, punctuated_text
from dubcore.translate.prompts import Message, extract_json, lang_name

log = logging.getLogger(__name__)

ChatFn = Callable[..., str]
TOKENS_BASE = 400
TOKENS_PER_UNIT = 70
TOKENS_MAX = 16_000
GENDER_VI = {"male": "nam", "female": "nữ"}
_PLABEL = re.compile(r"\bP\d+\b")


def short_labels(units: Sequence[Unit]) -> dict[str, str]:
    """Nhãn thô -> P1, P2… theo tổng thời gian nói giảm dần."""
    total: dict[str, float] = {}
    for u in units:
        total[u.label] = total.get(u.label, 0.0) + u.duration
    order = sorted(total, key=lambda lab: (-total[lab], lab))
    return {lab: f"P{i + 1}" for i, lab in enumerate(order)}


def _strength(u: Unit, strong_margin: float, strong_min_s: float, strong_share: float) -> str:
    """Giống dubcore.audio.attribution._strong: đủ dài, trọn trong lượt, biên embedding đủ lớn."""
    if u.nonverbal or u.duration < strong_min_s or u.share < strong_share:
        return "yếu"
    _lab, _sim, margin = u.acoustic_best
    return "chắc" if margin is None or margin >= strong_margin else "yếu"


def attribution_messages(units: Sequence[Unit], short: Mapping[str, str], src_lang: str,
                         strong: tuple[float, float, float] = (0.15, 1.5, 0.9)) -> list[Message]:
    lang = lang_name(src_lang)
    total: dict[str, float] = {}
    gender: dict[str, dict[str, int]] = {}
    for u in units:
        total[u.label] = total.get(u.label, 0.0) + u.duration
        if u.gender:
            gender.setdefault(u.label, {}).setdefault(u.gender, 0)
            gender[u.label][u.gender] += 1
    cast_lines = []
    for lab, name in sorted(short.items(), key=lambda kv: int(kv[1][1:])):
        if lab not in total:
            continue
        g = gender.get(lab)
        gtxt = GENDER_VI.get(max(g.items(), key=lambda kv: kv[1])[0], "?") if g else "?"
        cast_lines.append(f"- {name}: nói {total[lab]:.0f} giây, giọng {gtxt}")
    rules = (
        f"Bạn là biên tập viên lồng tiếng, đang kiểm tra AI NÓI câu nào trong một đoạn phim ({lang}).\n"
        "Một model nghe giọng đã chia lời thoại thành các đơn vị theo thời gian và gán nhãn người nói "
        "P1, P2… Model nghe giọng hay sai ở: lời rất ngắn (một hai chữ như \"是\", \"Yes\", \"那\"), "
        "tiếng cười, tiếng "
        "hét, tiếng khóc, câu đáp chen giữa, và chỗ hai người nói nối nhau trong cùng một câu. Nhãn ghi "
        "\"chắc\" là model nghe giọng rất chắc (đừng đổi nếu không có lý do rõ); \"yếu\" là không chắc.\n"
        "Dựa vào nội dung, mạch hội thoại (hỏi – đáp, ra lệnh – vâng dạ, ai gọi ai), vai trò nhân vật "
        "và giới "
        "tính giọng, cho MỖI đơn vị biết:\n"
        "- \"s\": người nói, một nhãn P… có sẵn, hoặc \"NEW\" nếu chắc chắn là người chưa có nhãn nào;\n"
        "- \"c\": độ tin 0–1;\n"
        "- \"nv\": true nếu đơn vị chỉ là tiếng cười, tiếng hét, tiếng khóc, tiếng thở, tiếng rên "
        "(không có lời);\n"
        "- \"end\": true nếu câu nói kết thúc ở cuối đơn vị này;\n"
        "- \"t\": lời của đơn vị có thêm dấu câu, KHÔNG thêm, bớt hay đổi chữ nào;\n"
        "- \"r\": lý do ngắn bằng tiếng Việt (tối đa 12 từ) khi \"s\" khác nhãn của model.\n"
        "Ngoài ra trả:\n"
        "- \"merge\": các cặp nhãn thực ra là cùng một nhân vật, ví dụ [[\"P3\", \"P7\"]] "
        "(chỉ khi rõ ràng);\n"
        "- \"fix\": lỗi chép đồng âm rõ ràng làm sai nghĩa, "
        "[{\"u\": id, \"from\": \"...\", \"to\": \"...\"}];\n"
        "- \"cast\": {\"P1\": \"tên hoặc vai trò, giới tính\"} cho các nhãn có trong đoạn.\n"
        "Trả về đúng một đối tượng JSON "
        "{\"units\": {\"<id>\": {\"s\", \"c\", \"nv\", \"end\", \"t\", \"r\"}}, "
        "\"merge\": [...], \"fix\": [...], \"cast\": {...}} có đủ mọi id, không thêm chữ nào khác.\n"
    )
    lines = [rules, "Nhân vật theo model nghe giọng:", *cast_lines, "",
             "Các đơn vị (id | giây | nhãn model, mức chắc | giọng | lời):"]
    for u in units:
        g = GENDER_VI.get(u.gender or "", "?")
        lines.append(f"{u.uid} | {u.start:.1f}–{u.end:.1f} | {short.get(u.label, u.label)} "
                     f"{_strength(u, *strong)} | {g} | {u.text}")
    return [{"role": "user", "content": "\n".join(lines)}]


def _num(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return max(0.0, min(1.0, float(value)))
    try:
        return max(0.0, min(1.0, float(str(value))))
    except (TypeError, ValueError):
        return None


def _flag(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("true", "1", "yes", "có")


def parse_attribution(text: str, units: Sequence[Unit], short: Mapping[str, str]) -> LLMResult | None:
    """LLMResult từ câu trả lời; sai dạng (không có khoá units) thì None."""
    data = extract_json(text)
    if not isinstance(data, Mapping) or not isinstance(data.get("units"), Mapping):
        return None
    back = {v: k for k, v in short.items()}
    by_id = {u.uid: u for u in units}
    res = LLMResult()
    for key, raw in data["units"].items():
        m = re.search(r"\d+", str(key))
        if m is None or not isinstance(raw, Mapping):
            continue
        uid = int(m.group(0))
        u = by_id.get(uid)
        if u is None:
            continue
        spk_raw = str(raw.get("s") or "").strip().upper()
        speaker = "NEW" if spk_raw == "NEW" else back.get(spk_raw)
        reason = (str(raw.get("r")).strip()[:200] or None) if raw.get("r") else None
        if reason:
            reason = reason_refs(reason, back)
        res.decisions[uid] = Decision(speaker=speaker, confidence=_num(raw.get("c")), reason=reason,
                                      nonverbal=_flag(raw.get("nv")), sentence_end=_flag(raw.get("end")),
                                      text=punctuated_text(u.text, raw.get("t")))
    for pair in data.get("merge") or []:
        if isinstance(pair, (list, tuple)) and len(pair) == 2:
            a, b = back.get(str(pair[0]).strip().upper()), back.get(str(pair[1]).strip().upper())
            if a and b and a != b:
                res.merges.append((a, b))
    for fix in data.get("fix") or []:
        if isinstance(fix, Mapping) and fix.get("from") and fix.get("to"):
            m = re.search(r"\d+", str(fix.get("u")))
            uid = int(m.group(0)) if m else None
            if uid in by_id:
                res.corrections.append({"unit": uid, "segment": by_id[uid].seg_id,
                                        "from": str(fix["from"])[:40], "to": str(fix["to"])[:40],
                                        "note": str(fix.get("note") or "")[:120]})
    cast = data.get("cast")
    if isinstance(cast, Mapping):
        for k, v in cast.items():
            lab = back.get(str(k).strip().upper())
            if lab and isinstance(v, str) and v.strip():
                res.cast[lab] = {"description": v.strip()[:120]}
    return res


def reason_refs(reason: str, back: Mapping[str, str]) -> str:
    """P1, P2… trong lý do của LLM -> {nhãn thô}; relabel của khâu diarize đổi tiếp thành {SPK_n}, giao diện
    thay bằng tên nhân vật. Nhãn P không có trong bảng thì giữ nguyên (giao diện hiện lời nhắc chung)."""
    return _PLABEL.sub(lambda m: "{" + back[m.group(0)] + "}" if m.group(0) in back else m.group(0), reason)


def windows(n: int, size: int, overlap: int) -> list[tuple[int, int]]:
    size = max(10, int(size))
    overlap = max(0, min(int(overlap), size // 2))
    if n <= size:
        return [(0, n)]
    out: list[tuple[int, int]] = []
    start = 0
    while start < n:
        end = min(n, start + size)
        out.append((start, end))
        if end >= n:
            break
        start = end - overlap
    return out


def ask_attribution(chat: ChatFn, units: Sequence[Unit], src_lang: str, window: int = 80, overlap: int = 15,
                    strong: tuple[float, float, float] = (0.15, 1.5, 0.9)) -> LLMResult:
    """Hỏi LLM theo cửa sổ, gộp kết quả (xem đầu module). Cửa sổ trả sai dạng hai lần thì bỏ (đơn vị trong đó
    không có quyết định của LLM: luật hợp nhất giữ nhãn âm học)."""
    units = sorted(units, key=lambda u: u.start)
    short = short_labels(units)
    merged = LLMResult()
    best_dist: dict[int, int] = {}
    for a, b in windows(len(units), window, overlap):
        part = units[a:b]
        msgs = attribution_messages(part, short, src_lang, strong)
        budget = min(TOKENS_MAX, TOKENS_BASE + TOKENS_PER_UNIT * len(part))
        text = chat(msgs, max_new_tokens=budget, temperature=0.0)
        got = parse_attribution(text, part, short)
        if got is None:
            log.warning("LLM gán người nói trả sai dạng ở đơn vị %d–%d, hỏi lại một lần", a, b - 1)
            retry = [*msgs, {"role": "assistant", "content": text[:2000]},
                     {"role": "user", "content": "Câu trả lời trước không phải JSON hợp lệ hoặc thiếu khoá "
                                                 "units. Chỉ trả về đúng một đối tượng JSON theo yêu cầu."}]
            got = parse_attribution(chat(retry, max_new_tokens=budget, temperature=0.0), part, short)
        if got is None:
            continue
        for k, u in enumerate(part):
            dec = got.decisions.get(u.uid)
            if dec is None:
                continue
            dist = min(k, len(part) - 1 - k)
            if dist >= best_dist.get(u.uid, -1):
                merged.decisions[u.uid] = dec
                best_dist[u.uid] = dist
        merged.merges += [m for m in got.merges if m not in merged.merges]
        merged.corrections += got.corrections
        for lab, info in got.cast.items():
            merged.cast.setdefault(lab, info)
    return merged


__all__ = ["ask_attribution", "attribution_messages", "parse_attribution", "reason_refs", "short_labels",
           "windows"]
