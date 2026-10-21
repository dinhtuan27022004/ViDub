"""Prompt cho adapter dịch dạng LLM chat (qwen25_hf, qwen25_gguf) và cách đọc câu trả lời.

Mỗi hàm *_messages trả danh sách tin nhắn chat [{"role": "system"|"user", "content": ...}] để adapter đưa
vào tokenizer.apply_chat_template (transformers) hoặc create_chat_completion (llama.cpp). LLM được yêu cầu trả
DUY NHẤT một đối tượng JSON; các hàm parse_* đọc chịu lỗi: bỏ rào ```json, lấy đối tượng JSON đầu tiên, sửa
dấu phẩy thừa, nhận khoá "12", "seg_00012", "[12]", và lùi về dạng dòng "[12] lời dịch" khi không có JSON.

Theo mục Giao diện nội bộ, mỗi câu trong prompt dịch ghi "Người nói: Lão Trương (tự xưng: tôi). Người nghe:
Nhân vật 2 (gọi là: anh)"; người nghe là cả nhóm thì "Người nghe: cả nhóm (gọi là: mọi người)"; kèm
glossary, tên nhân vật và ngân sách độ dài "Khoảng 8–11 âm tiết (tối đa 11)" (docs/adr/0993: tính bằng âm
tiết theo tốc độ nói của giọng TTS; item không có ngân sách âm tiết thì lùi về "Tối đa 46 ký tự"). Câu ngữ
cảnh (trước, sau) chỉ để hiểu mạch, không dịch. Prompt yêu cầu dịch theo ý như lời thoại tự nhiên, không
dịch từng chữ, nói đủ để lấp thời gian câu gốc và không bao giờ vượt số âm tiết tối đa.

Văn nói đời thường (docs/adr/0997): SPOKEN_STYLE (câu ngắn, khẩu ngữ, tiểu từ cuối câu, tránh văn viết
và Hán Việt nặng, không dịch kiểu máy, giữ độ mạnh cảm xúc) và STYLE_EXAMPLES (cặp "Tránh" -> "Nên",
nguồn tiếng Anh và tiếng Trung) nằm trong prompt hệ thống của translate_messages (cũng dùng cho
retranslate và dịch lại đầy đủ hơn); shorten_messages nhắc giữ văn nói. Khi ctx.allow_keep, LLM được trả
đúng KEEP_MARKER "<GIỮ>" cho câu chỉ là âm thanh không lời (dubcore.translate.nonverbal); retranslate
tắt quyền này.
"""

from __future__ import annotations

import json
import re
import unicodedata
from typing import Any, Callable, Mapping, Sequence

from dubcore.core.interfaces import TranslateItem
from dubcore.translate.api import ADDRESSEE_ALL, LANG_NAMES, ContextLine, TranslateContext
from dubcore.translate.budget import count_syllables
from dubcore.translate.nonverbal import KEEP_MARKER

Message = dict[str, str]

# Chữ Hán (CJK Unified Ideographs, mở rộng A..F, tương thích): bản dịch không được còn ký tự này.
HAN_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U0002ebef\U00030000-\U0003134f]")
_FENCE = re.compile(r"```(?:json|JSON)?\s*(.*?)```", re.DOTALL)
_TRAILING_COMMA = re.compile(r",\s*([}\]])")
_LINE_ITEM = re.compile(r"^\s*[-*•]?\s*\[?\s*(?:seg_)?0*(\d{1,5})\s*\]?\s*[:：.)\-–—=]?\s*(.+?)\s*$")
_ID_KEY = re.compile(r"^\s*\[?\s*(?:seg_|id\s*)?0*(\d{1,5})\s*\]?\s*$", re.IGNORECASE)
_QUOTES = "\"'“”‘’«»「」『』"
SAMPLE_CHARS = 160               # cắt câu mẫu trong prompt address_suggest
RELATION_SAMPLES_PER_SPEAKER = 8
TERM_SAMPLES_PER_PAIR = 3
RELATION_PROMPT_CHARS = 6000     # giữ prompt quan hệ trong ngữ cảnh 8192 token của bản GGUF


def has_han(text: str) -> bool:
    return bool(HAN_RE.search(text or ""))


def lang_name(lang: str) -> str:
    return LANG_NAMES.get(lang, "tiếng nước ngoài")


def _quote(term: str) -> str:
    return f"“{term}”"


def _speaker_line(item: TranslateItem, ctx: TranslateContext) -> str:
    """"Người nói: Lão Trương (tự xưng: tôi). Người nghe: Nhân vật 2 (gọi là: anh)"."""
    parts = [f"Người nói: {ctx.name_of(item.speaker)}"]
    if item.self_term:
        parts[0] += f" (tự xưng: {item.self_term})"
    if item.addressee:
        listener = f"Người nghe: {ctx.name_of(item.addressee)}"
        if item.address_term:
            listener += f" (gọi là: {item.address_term})"
        parts.append(listener)
    return ". ".join(parts)


def budget_text(item: TranslateItem) -> str:
    """Ngân sách độ dài ghi trong prompt: "Nhắm 10 âm tiết (được 9–11, tối đa 11)." khi có số mục tiêu
    (docs/adr/1008), "Khoảng 8–11 âm tiết (tối đa 11)." hoặc "Tối đa 46 ký tự."."""
    if item.max_syllables and item.target_syllables:
        low = item.min_syllables or item.target_syllables
        if low < item.max_syllables:
            return (f"Nhắm {item.target_syllables} âm tiết (được {low}–{item.max_syllables}, "
                    f"tối đa {item.max_syllables}).")
        return f"Nhắm {item.target_syllables} âm tiết (tối đa {item.max_syllables})."
    if item.max_syllables:
        low = item.min_syllables
        if low and low < item.max_syllables:
            return f"Khoảng {low}–{item.max_syllables} âm tiết (tối đa {item.max_syllables})."
        return f"Khoảng {item.max_syllables} âm tiết (tối đa {item.max_syllables})."
    if item.max_chars:
        return f"Tối đa {item.max_chars} ký tự."
    return ""


def _context_block(title: str, lines: Sequence[ContextLine], ctx: TranslateContext) -> list[str]:
    if not lines:
        return []
    out = [title]
    for line in lines:
        vi = f" → {line['vi']}" if line.get("vi") else ""
        out.append(f"- {ctx.name_of(line.get('speaker'))}: {line['text']}{vi}")
    return out + [""]


def _glossary_block(glossary: Sequence[tuple[str, str]], texts: Sequence[str]) -> list[str]:
    """Chỉ đưa thuật ngữ có xuất hiện trong lô (đỡ tốn ngữ cảnh), giữ thứ tự của job."""
    joined = "\n".join(texts)
    used = [(src, vi) for src, vi in glossary if src and src in joined]
    if not used:
        return []
    return ["Thuật ngữ bắt buộc (dịch đúng như sau):", *[f"- {src} → {vi}" for src, vi in used], ""]


def _names_block(ctx: TranslateContext, labels: Sequence[str | None]) -> list[str]:
    seen = [lab for lab in dict.fromkeys(labels) if lab and lab != ADDRESSEE_ALL]
    if not seen:
        return []
    return ["Tên nhân vật: " + "; ".join(f"{ctx.name_of(lab)}" for lab in seen), ""]


def _notes_block(ctx: TranslateContext) -> list[str]:
    if not ctx.notes:
        return []
    return ["Lưu ý thêm:", *[f"- {n}" for n in ctx.notes], ""]


def _json_keys(items: Sequence[TranslateItem]) -> str:
    return ", ".join(f'"{it.id}"' for it in items)


# Văn nói đời thường (docs/adr/0997): lời lồng tiếng phải nghe như người Việt nói thật trong phim.
SPOKEN_STYLE = (
    "Phong cách: VĂN NÓI ĐỜI THƯỜNG như người Việt nói chuyện thật trong phim lồng tiếng.\n"
    "- Câu ngắn, gọn, dễ nói thành tiếng; dùng từ khẩu ngữ quen thuộc.\n"
    "- Dùng tiểu từ cuối câu khi hợp ngữ cảnh để câu có giọng nói (à, ư, nhé, nhỉ, đấy, chứ, mà, thôi, cơ, "
    "hả, vậy), không lạm dụng.\n"
    "- Tránh văn viết, văn chương, từ Hán Việt nặng nề, trừ khi nhân vật hay hoàn cảnh thật sự trang trọng "
    "(vua chúa, phiên toà, diễn văn): \"phẩm hạnh\" → \"đức tính\", \"không tưởng\" → \"không ai ngờ tới\", "
    "\"hiểm họa\" → \"mối nguy\".\n"
    "- Không dịch kiểu máy, không bê cấu trúc câu gốc: chọn động từ và đại từ hợp ngữ cảnh (\"have\" "
    "không mặc định là \"có\"; người thứ ba thân quen là \"cậu ấy\", \"cô ấy\" chứ không phải \"anh ta\", "
    "\"cô ta\" khi không có ý coi thường): \"I have his memories\" → \"Tôi mang ký ức của cậu ấy\" (không "
    "nói \"Tôi có ký ức của anh ta\"); không dùng \"một cách\"; không xâu chuỗi nhiều chữ \"của\"; tránh bị "
    "động \"bị/được\" và đại từ thừa khi tiếng Việt không cần.\n"
    "- Giữ nguyên độ mạnh của cảm xúc và câu chửi, không làm nhẹ đi hay nặng thêm.\n"
    "- Dịch theo ý: được đổi trật tự, tách hay gộp ý cho thuận miệng, miễn đúng nghĩa và đúng ngữ cảnh."
)
# Cặp ví dụ cứng -> tự nhiên (chỉ bản "Nên" là câu trả lời); không lấy từ phim thật để khỏi lệch đánh giá.
STYLE_EXAMPLES: tuple[tuple[str, str, str], ...] = (
    ("I don't think that's a good idea.", "Tôi không nghĩ đó là một ý tưởng tốt.", "Tôi thấy không ổn đâu."),
    ("You have to do it carefully.", "Anh phải làm điều đó một cách cẩn thận.", "Anh phải làm cẩn thận đấy."),
    ("What the hell are you doing here?", "Anh đang làm cái quái gì ở đây vậy?",
     "Anh mò đến đây làm cái quái gì thế?"),
    ("The safety of our people is the king's duty.",
     "Sự an toàn của người dân của chúng ta là trách nhiệm của nhà vua.",
     "Lo cho dân được yên là việc của nhà vua."),
    ("我已经尽力了，你还想怎么样？", "Tôi đã cố gắng hết sức rồi, anh còn muốn như thế nào nữa?",
     "Tôi cố hết sức rồi, anh còn muốn gì nữa hả?"),
    ("这件事你别管了。", "Việc này anh đừng quản nữa.", "Chuyện này anh kệ đi."),
)


def style_examples_text() -> str:
    """Khối ví dụ văn nói: "- Gốc: ... | Tránh: ... | Nên: ..."."""
    lines = ["Ví dụ văn nói (chỉ bản \"Nên\" là cách dịch đúng):"]
    lines += [f"- Gốc: {src} | Tránh: {stiff} | Nên: {good}" for src, stiff, good in STYLE_EXAMPLES]
    return "\n".join(lines)


# Ví dụ một lượt hỏi đáp trong prompt hệ thống: model nhỏ hay chép lại phần mô tả nếu không có ví dụ.
TRANSLATE_EXAMPLE = (
    "Ví dụ:\n"
    "Câu cần dịch:\n"
    "[7] Người nói: Mai (tự xưng: em). Người nghe: Hùng (gọi là: anh). Khoảng 6–8 âm tiết (tối đa 8).\n"
    "Lời gốc: Where have you been all night?\n"
    "[8] Người nói: Hùng (tự xưng: anh). Người nghe: Mai (gọi là: em). Khoảng 4–5 âm tiết (tối đa 5).\n"
    "Lời gốc: I was at work.\n"
    "[9] Người nói: Hùng (tự xưng: anh). Người nghe: Mai (gọi là: em). Khoảng 1–2 âm tiết (tối đa 2).\n"
    "Lời gốc: Aaargh!\n"
    "Trả lời: {\"7\": \"Cả đêm qua anh đi đâu vậy?\", \"8\": \"Anh đi làm mà.\", \"9\": \"<GIỮ>\"}"
)
TRANSLATE_EXAMPLE_NO_KEEP = (
    "Ví dụ:\n"
    "Câu cần dịch:\n"
    "[7] Người nói: Mai (tự xưng: em). Người nghe: Hùng (gọi là: anh). Khoảng 6–8 âm tiết (tối đa 8).\n"
    "Lời gốc: Where have you been all night?\n"
    "[8] Người nói: Hùng (tự xưng: anh). Người nghe: Mai (gọi là: em). Khoảng 4–5 âm tiết (tối đa 5).\n"
    "Lời gốc: I was at work.\n"
    "Trả lời: {\"7\": \"Cả đêm qua anh đi đâu vậy?\", \"8\": \"Anh đi làm mà.\"}"
)
KEEP_RULE = (
    f"7. Câu chỉ là âm thanh không lời (tiếng hét, tiếng cười, tiếng thở, rên, ậm ừ, cảm thán như \"Aaah!\", "
    f"\"Hngh!\", \"啊——\") thì trả đúng \"{KEEP_MARKER}\" để giữ tiếng gốc của diễn viên. Câu có chữ mang "
    "nghĩa (\"No!\", \"Help!\", \"Wait!\", \"不！\", \"救命！\") thì phải dịch. Câu vừa cảm thán vừa "
    "có lời thì dịch phần có lời; tiếng cảm thán giữ hay bỏ tuỳ cho tự nhiên.\n"
)
NO_KEEP_RULE = f"7. Mọi câu đều phải dịch thành lời tiếng Việt; không trả \"{KEEP_MARKER}\".\n"
MUST_TRANSLATE_NOTE = ("Câu này có lời nói thật: phải dịch thành lời tiếng Việt, không trả "
                       f"\"{KEEP_MARKER}\", không để trống.")
# Dấu hiệu model chép lại phần mô tả của prompt thay cho câu dịch.
_ECHO = re.compile(r"\((?:tự xưng|gọi là)\s*:|tối đa \d+ (?:ký tự|âm tiết)|khoảng \d+\s*[–-]\s*\d+ âm tiết"
                   r"|người nói\s*:|người nghe\s*:|lời gốc\s*:|câu cần dịch|lời việt hiện tại", re.IGNORECASE)


def looks_like_echo(text: str) -> bool:
    """Câu trả lời là phần mô tả của prompt bị chép lại (ví dụ "Lão Trương (tự xưng: tôi)")."""
    return bool(_ECHO.search(text or ""))


def translate_messages(items: Sequence[TranslateItem], src_lang: str, glossary: Sequence[tuple[str, str]],
                       ctx: TranslateContext | None = None) -> list[Message]:
    """Prompt dịch một lô câu (có ngữ cảnh trước/sau, xưng hô, ngân sách âm tiết, thuật ngữ)."""
    ctx = ctx or TranslateContext()
    system = (
        f"Bạn là biên dịch viên lồng tiếng phim. Dịch lời thoại {lang_name(src_lang)} sang tiếng Việt theo Ý "
        "NGHĨA, như lời thoại tự nhiên người Việt nói trong phim, KHÔNG dịch từng chữ; giữ đúng nghĩa, cảm "
        "xúc và giọng điệu của câu gốc. Lời dịch sẽ được đọc lồng tiếng vào đúng khoảng thời gian câu gốc "
        "nói.\n"
        + SPOKEN_STYLE + "\n"
        "Quy tắc:\n"
        "1. Chỉ dịch các câu ở mục \"Câu cần dịch\"; câu ngữ cảnh chỉ để hiểu mạch truyện.\n"
        "2. Mỗi câu ghi người nói, người nghe và cách xưng hô: gọi người nghe ĐÚNG bằng từ sau "
        "\"gọi là\", tự xưng ĐÚNG bằng từ sau \"tự xưng\"; không thay bằng đại từ khác (bạn, cậu, mày, "
        "tôi...). Câu không nhắc tới người nghe hay bản thân thì không cần thêm từ xưng hô.\n"
        "3. Độ dài tính bằng ÂM TIẾT: mỗi tiếng tiếng Việt là một âm tiết, số đọc thành chữ (\"19\" là "
        "\"mười chín\", 2 âm tiết), dấu câu không tính. Mỗi câu ghi số âm tiết nên nhắm tới (đọc vừa khít "
        "thời gian nhân vật nói) và khoảng được phép: cố viết ĐÚNG hoặc sát con số nhắm tới để lời Việt dài "
        "bằng lời gốc, không ngắn hơn nhiều; TUYỆT ĐỐI không vượt quá số âm tiết tối đa. Muốn dài hơn thì chọn cách nói đầy đủ, tự nhiên hơn, không thêm thông tin mới, không "
        "thêm từ đệm vô nghĩa.\n"
        "4. Giữ đúng thuật ngữ và tên nhân vật đã cho.\n"
        "5. Không để lại chữ Hán, không phiên âm, không giải thích, không ghi chú.\n"
        "6. Chỉ trả về một đối tượng JSON, khoá là mã câu, giá trị là câu thoại tiếng Việt đã dịch. Không "
        "chép lại phần mô tả (Người nói, Người nghe, tự xưng, gọi là, Khoảng ... âm tiết).\n"
        + (KEEP_RULE if ctx.allow_keep else NO_KEEP_RULE)
        + style_examples_text() + "\n"
        + (TRANSLATE_EXAMPLE if ctx.allow_keep else TRANSLATE_EXAMPLE_NO_KEEP)
    )
    if ctx.strict_address:
        system += ("\nLần dịch trước dùng sai cách xưng hô. Lần này bắt buộc dùng đúng từ gọi và từ tự xưng "
                   "được ghi cho từng câu.")
    texts = [it.text for it in items] + [ln["text"] for ln in [*ctx.before, *ctx.after]]
    user: list[str] = []
    user += _glossary_block(_glossary_list(glossary), texts)
    user += _names_block(ctx, [it.speaker for it in items] + [it.addressee for it in items])
    user += _context_block("Ngữ cảnh trước (không dịch):", ctx.before, ctx)
    user.append("Câu cần dịch:")
    for it in items:
        head = f"[{it.id}] {_speaker_line(it, ctx)}."
        budget = budget_text(it)
        if budget:
            head += f" {budget}"
        user.append(head)
        if ctx.strict_address and (it.address_term or it.self_term):
            must = []
            if it.address_term:
                must.append(f"gọi người nghe là {_quote(it.address_term)}")
            if it.self_term:
                must.append(f"tự xưng là {_quote(it.self_term)}")
            user.append("BẮT BUỘC: " + ", ".join(must) + ".")
        user.append(f"Lời gốc: {it.text}")
    user.append("")
    user += _context_block("Ngữ cảnh sau (không dịch):", ctx.after, ctx)
    if ctx.hint:
        user += [f"Gợi ý của người dùng: {ctx.hint}", ""]
    user += _notes_block(ctx)
    user.append(f"Trả về JSON với đủ các khoá: {_json_keys(items)}.")
    return [{"role": "system", "content": system}, {"role": "user", "content": "\n".join(user).strip()}]


def shorten_messages(items: Sequence[TranslateItem], current_vi: Sequence[str],
                     glossary: Sequence[tuple[str, str]] = (),
                     ctx: TranslateContext | None = None) -> list[Message]:
    """Prompt "Rút gọn giúp tôi": viết lại lời Việt ít âm tiết hơn, giữ nghĩa, giữ đúng từ gọi và từ tự
    xưng."""
    ctx = ctx or TranslateContext()
    system = (
        "Bạn là biên tập viên lồng tiếng phim. Viết lại mỗi lời Việt cho ngắn hơn, giữ nghĩa và cảm xúc, "
        "vẫn là lời thoại tự nhiên theo văn nói đời thường (không cắt cụt thành văn tắt, không chuyển "
        "sang văn viết hay từ Hán Việt nặng nề; được dùng khẩu ngữ và tiểu từ cuối câu như à, nhé, đấy, "
        "mà, thôi).\n"
        "Quy tắc:\n"
        "1. Độ dài tính bằng âm tiết (mỗi tiếng là một âm tiết, số đọc thành chữ, dấu câu không tính). Không "
        "vượt quá số âm tiết tối đa của câu và phải ít âm tiết hơn lời hiện tại; nếu được thì vẫn giữ trong "
        "khoảng số âm tiết đã ghi để vừa thời gian câu gốc.\n"
        "2. Giữ ĐÚNG từ gọi người nghe và từ tự xưng đã ghi; giữ thuật ngữ và tên nhân vật.\n"
        "3. Không thêm ý mới, không giải thích, không chép lại phần mô tả của câu, không trả "
        f"\"{KEEP_MARKER}\".\n"
        "4. Chỉ trả về một đối tượng JSON, khoá là mã câu, giá trị là lời Việt mới, ví dụ "
        "{\"31\": \"Sao giờ mới tới?\"}."
    )
    user: list[str] = []
    texts = [it.text for it in items] + list(current_vi)
    user += _glossary_block(_glossary_list(glossary), texts)
    user += _context_block("Ngữ cảnh trước:", ctx.before, ctx)
    user.append("Câu cần rút gọn:")
    for it, vi in zip(items, current_vi):
        head = f"[{it.id}] {_speaker_line(it, ctx)}."
        budget = budget_text(it)
        if budget:
            head += f" {budget}"
        size = f"{count_syllables(vi)} âm tiết" if it.max_syllables else f"{len(vi)} ký tự"
        user += [head, f"Lời gốc: {it.text}", f"Lời Việt hiện tại ({size}): {vi}"]
    user.append("")
    user += _context_block("Ngữ cảnh sau:", ctx.after, ctx)
    user += _notes_block(ctx)
    user.append(f"Trả về JSON với đủ các khoá: {_json_keys(items)}.")
    return [{"role": "system", "content": system}, {"role": "user", "content": "\n".join(user).strip()}]


def _speaker_desc(label: str, ctx: TranslateContext) -> str:
    info = ctx.speakers.get(label) or {}
    gender = {"male": "nam", "female": "nữ"}.get(str(info.get("gender")), "chưa rõ giới tính")
    return f"{label}: {ctx.name_of(label)} (giới tính đoán theo giọng: {gender})"


def _clip(text: str, limit: int = SAMPLE_CHARS) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def addressee_messages(items: Sequence[TranslateItem], speakers: Sequence[str], src_lang: str,
                       ctx: TranslateContext | None = None) -> list[Message]:
    """Prompt suy người nghe của từng câu trong một cửa sổ hội thoại."""
    ctx = ctx or TranslateContext()
    system = (
        "Bạn phân tích hội thoại phim để biết mỗi câu đang nói với ai. Với mỗi câu, chọn người nghe là MỘT "
        "nhân vật khác người nói (ghi mã SPK_n), hoặc \"all\" khi câu nói với cả nhóm hay không nói với "
        "ai cụ thể. Dựa vào lời thoại, câu trước và câu sau.\n"
        "Chỉ trả về một đối tượng JSON, khoá là mã câu, giá trị là mã người nghe, ví dụ "
        "{\"12\": \"SPK_1\", \"13\": \"all\"}."
    )
    user = ["Nhân vật:", *[f"- {_speaker_desc(lab, ctx)}" for lab in speakers], "",
            f"Đoạn hội thoại ({lang_name(src_lang)}):"]
    for it in items:
        user.append(f"[{it.id}] {it.speaker} ({ctx.name_of(it.speaker)}): {_clip(it.text)}")
    user += ["", f"Trả về JSON với đủ các khoá: {_json_keys(items)}."]
    return [{"role": "system", "content": system}, {"role": "user", "content": "\n".join(user)}]


def relation_messages(items: Sequence[TranslateItem], speakers: Sequence[str], src_lang: str,
                      ctx: TranslateContext | None = None) -> list[Message]:
    """Prompt suy quan hệ (tuổi, giới, vai) của mọi nhân vật, một lượt cho cả phim."""
    ctx = ctx or TranslateContext()
    system = (
        "Bạn phân tích nhân vật trong phim để chọn cách xưng hô tiếng Việt. Với mỗi nhân vật cho biết:\n"
        "- age_group: \"older\" (lớn tuổi), \"younger\" (trẻ hơn), \"peer\" (trung niên, ngang hàng) "
        "hoặc null nếu không rõ;\n"
        "- gender: \"male\", \"female\" hoặc null;\n"
        "- role: \"superior\" (cấp trên, người có vị thế cao), \"subordinate\" (cấp dưới), \"peer\" (ngang "
        "hàng) hoặc null.\n"
        "Chỉ trả về một đối tượng JSON, khoá là mã nhân vật, ví dụ "
        "{\"SPK_0\": {\"age_group\": \"older\", \"gender\": \"male\", \"role\": null}}."
    )
    user = ["Nhân vật:", *[f"- {_speaker_desc(lab, ctx)}" for lab in speakers], "",
            f"Lời thoại tiêu biểu ({lang_name(src_lang)}):"]
    budget = RELATION_PROMPT_CHARS
    for lab in speakers:
        lines = [it for it in items if it.speaker == lab]
        lines = sorted(lines, key=lambda it: len(it.text), reverse=True)[:RELATION_SAMPLES_PER_SPEAKER]
        user.append(f"{lab} ({ctx.name_of(lab)}):")
        for it in sorted(lines, key=lambda it: it.id):
            listener = f" [nói với {ctx.name_of(it.addressee)}]" if it.addressee else ""
            line = f"  -{listener} {_clip(it.text)}"
            if budget - len(line) < 0:
                break
            budget -= len(line)
            user.append(line)
    user += ["", f"Trả về JSON với đủ các khoá: {', '.join(json.dumps(s) for s in speakers)}."]
    return [{"role": "system", "content": system}, {"role": "user", "content": "\n".join(user)}]


def pair_key(a: str, b: str) -> str:
    return f"{a}->{b}"


def term_messages(pairs: Mapping[tuple[str, str], Sequence[str]], counts: Mapping[tuple[str, str], int],
                  relation: Mapping[str, Mapping[str, Any]], ctx: TranslateContext | None = None
                  ) -> list[Message]:
    """Prompt gợi ý từ gọi cho từng cặp người nói -> người nghe (kể cả "all"), kèm câu mẫu của cặp."""
    ctx = ctx or TranslateContext()
    system = (
        "Bạn chọn cách xưng hô tiếng Việt cho phim lồng tiếng. Với mỗi cặp người nói -> người nghe, chọn "
        "MỘT từ tiếng Việt (không dùng chữ Hán, không dùng tên riêng) người nói dùng để gọi người nghe, "
        "ví dụ: anh, chị, em, ông, bà, cô, chú, bác, cậu, cháu, bạn, sếp, mày; khi nói với cả nhóm: "
        "mọi người, các bạn, các anh, các em. Dựa vào tuổi, giới tính, vai vế và giọng điệu của câu mẫu.\n"
        "Câu mẫu là tiếng nước ngoài: không chép từ trong câu mẫu mà chọn từ tiếng Việt tương ứng (ví dụ "
        "您 hay \"sir\" với người lớn tuổi thường là \"ông\" hoặc \"bác\", 你们 hay \"guys\" là "
        "\"mọi người\").\n"
        "Chỉ trả về một đối tượng JSON, khoá dạng \"SPK_0->SPK_1\", giá trị là từ gọi, ví dụ "
        "{\"SPK_0->SPK_1\": \"anh\", \"SPK_1->all\": \"mọi người\"}."
    )
    age = {"older": "lớn tuổi", "younger": "trẻ hơn", "peer": "ngang hàng"}
    role = {"superior": "cấp trên", "subordinate": "cấp dưới", "peer": "ngang hàng"}
    gender = {"male": "nam", "female": "nữ"}
    user = ["Nhân vật:"]
    for lab, rel in relation.items():
        parts = (gender.get(str(rel.get("gender")), ""), age.get(str(rel.get("age_group")), ""),
                 role.get(str(rel.get("role")), ""))
        desc = ", ".join(x for x in parts if x) or "chưa rõ"
        user.append(f"- {lab}: {ctx.name_of(lab)} ({desc})")
    user += ["", "Các cặp cần chọn từ gọi:"]
    for (a, b), samples in pairs.items():
        n = counts.get((a, b), 0)
        user.append(f"{pair_key(a, b)}: {ctx.name_of(a)} nói với {ctx.name_of(b)} ({n} câu)")
        user += [f"  - {_clip(s)}" for s in samples]
    keys = ", ".join(json.dumps(pair_key(a, b)) for a, b in pairs)
    user += ["", f"Trả về JSON với đủ các khoá: {keys}."]
    return [{"role": "system", "content": system}, {"role": "user", "content": "\n".join(user)}]


def single_line_messages(item: TranslateItem, src_lang: str, glossary: Sequence[tuple[str, str]],
                         ctx: TranslateContext | None = None) -> list[Message]:
    """Dịch riêng một câu khi lô không đọc được (vẫn yêu cầu JSON nhưng chấp nhận câu trả lời trần)."""
    return translate_messages([item], src_lang, glossary, ctx)


def retry_json_message() -> Message:
    return {"role": "user", "content": "Câu trả lời trước không phải JSON hợp lệ hoặc thiếu khoá. Chỉ trả về "
                                       "đúng một đối tượng JSON theo yêu cầu, không thêm chữ nào khác."}


# ---- Đọc câu trả lời ----

def _glossary_list(glossary: Sequence[tuple[str, str]] | Sequence[Mapping[str, Any]]
                   ) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for g in glossary or []:
        if isinstance(g, Mapping):
            out.append((str(g.get("src") or ""), str(g.get("vi") or "")))
        else:
            out.append((str(g[0]), str(g[1])))
    return out


def _balanced(text: str, start: int) -> str | None:
    """Chuỗi JSON cân ngoặc bắt đầu từ text[start] ('{' hoặc '['), bỏ qua ngoặc trong chuỗi."""
    open_ch = text[start]
    close_ch = "}" if open_ch == "{" else "]"
    depth, in_str, esc = 0, False, False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
    return None


def _loads(raw: str) -> Any:
    for candidate in (raw, _TRAILING_COMMA.sub(r"\1", raw)):
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            continue
    return None


def extract_json(text: str) -> Any:
    """Đối tượng hoặc mảng JSON đầu tiên trong câu trả lời của LLM; không có thì None."""
    if not text:
        return None
    t = unicodedata.normalize("NFC", text).strip()
    candidates = [m.group(1).strip() for m in _FENCE.finditer(t)] + [t]
    for cand in candidates:
        value = _loads(cand)
        if isinstance(value, (dict, list)):
            return value
        for start, ch in enumerate(cand):
            if ch in "{[":
                block = _balanced(cand, start)
                if block is not None:
                    value = _loads(block)
                    if isinstance(value, (dict, list)):
                        return value
    return None


def clean_text(value: Any) -> str:
    """Lời Việt sạch: NFC, gộp khoảng trắng, bỏ ngoặc kép bao ngoài và mã câu lỡ chép vào."""
    if not isinstance(value, str):
        return ""
    t = unicodedata.normalize("NFC", value).replace("\n", " ").strip()
    t = re.sub(r"\s+", " ", t)
    t = re.sub(r"^\[\s*\d{1,5}\s*\]\s*", "", t)
    while len(t) >= 2 and t[0] in _QUOTES and t[-1] in _QUOTES:
        t = t[1:-1].strip()
    return t


def _id_of(key: Any) -> int | None:
    if isinstance(key, bool):
        return None
    if isinstance(key, int):
        return key
    m = _ID_KEY.match(str(key))
    return int(m.group(1)) if m else None


def parse_id_map(text: str, ids: Sequence[int]) -> dict[int, str]:
    """Câu trả lời dịch/rút gọn -> {id: lời Việt}; chỉ giữ id trong ids và giá trị không rỗng."""
    wanted = set(ids)
    out: dict[int, str] = {}
    data = extract_json(text)
    if isinstance(data, dict):
        for k, v in data.items():
            if isinstance(v, Mapping):   # {"12": {"vi": "..."}}
                v = v.get("vi") or v.get("text") or v.get("translation")
            sid = _id_of(k)
            if sid in wanted and clean_text(v):
                out[sid] = clean_text(v)
        if not out and len(ids) == 1 and len(data) == 1:
            only = next(iter(data.values()))
            if isinstance(only, str) and clean_text(only):
                out[ids[0]] = clean_text(only)
    elif isinstance(data, list):
        if data and all(isinstance(x, Mapping) and "id" not in x for x in data):
            # [{"12": "..."}, {"13": "..."}] hoặc [{"12": "...", "13": "..."}]: gộp thành một object.
            merged: dict[str, Any] = {}
            for x in data:
                merged.update({str(k): v for k, v in x.items()})
            return parse_id_map(json.dumps(merged, ensure_ascii=False), ids)
        if all(isinstance(x, Mapping) for x in data):
            for x in data:
                sid = _id_of(x.get("id"))
                v = x.get("vi") or x.get("text") or x.get("translation")
                if sid in wanted and clean_text(v):
                    out[sid] = clean_text(v)
        elif all(isinstance(x, str) for x in data) and len(data) == len(ids):
            for sid, v in zip(ids, data):
                if clean_text(v):
                    out[sid] = clean_text(v)
    if out:
        return out
    for line in (text or "").splitlines():                    # dạng dòng: [12] lời dịch / 12: lời dịch
        m = _LINE_ITEM.match(line)
        if m and int(m.group(1)) in wanted and clean_text(m.group(2)):
            out[int(m.group(1))] = clean_text(m.group(2))
    if not out and len(ids) == 1:                             # câu đơn trả lời trần
        plain = clean_text(text)
        if plain and not plain.startswith(("{", "[")):
            out[ids[0]] = plain
    return out


def parse_label_map(text: str, ids: Sequence[int],
                    normalize: Callable[[Any], str | None]) -> dict[int, str] | None:
    """Câu trả lời suy người nghe -> {id: SPK_n|"all"}; None khi không phải JSON object."""
    data = extract_json(text)
    if not isinstance(data, dict):
        return None
    wanted = set(ids)
    out: dict[int, str] = {}
    for k, v in data.items():
        sid = _id_of(k)
        label = normalize(v)
        if sid in wanted and label:
            out[sid] = label
    return out


def parse_relations(text: str, speakers: Sequence[str]) -> dict[str, dict[str, Any]] | None:
    """Câu trả lời quan hệ -> {SPK_n: {age_group, gender, role}} (chưa lọc giá trị); None khi sai dạng."""
    data = extract_json(text)
    if isinstance(data, list):
        data = {str(x.get("speaker") or x.get("id")): x for x in data if isinstance(x, Mapping)}
    if not isinstance(data, dict):
        return None
    wanted = {s.upper(): s for s in speakers}
    out: dict[str, dict[str, Any]] = {}
    for k, v in data.items():
        label = wanted.get(str(k).strip().upper())
        if label and isinstance(v, Mapping):
            out[label] = {key: (None if v.get(key) in ("null", "None", "") else v.get(key))
                          for key in ("age_group", "gender", "role")}
    return out


_PAIR_KEY = re.compile(r"^\s*(spk_\d+)\s*(?:->|→|=>|>|\||,|:|\s)\s*(spk_\d+|all)\s*$", re.IGNORECASE)


def parse_terms(text: str, pairs: Sequence[tuple[str, str]]) -> dict[tuple[str, str], str] | None:
    """Câu trả lời từ gọi -> {(from, to): term thô}; nhận khoá "SPK_0->SPK_1" hoặc dạng lồng
    {"SPK_0": {"SPK_1": ...}}. None khi không phải JSON object."""
    data = extract_json(text)
    if not isinstance(data, dict):
        return None
    wanted = set(pairs)
    out: dict[tuple[str, str], str] = {}

    def label(x: str) -> str:
        return "all" if x.lower() == "all" else x.upper()

    for k, v in data.items():
        if isinstance(v, Mapping):
            for k2, v2 in v.items():
                pair = (label(str(k).strip()), label(str(k2).strip()))
                if pair in wanted and isinstance(v2, str):
                    out[pair] = v2
            continue
        m = _PAIR_KEY.match(str(k))
        if m and isinstance(v, str):
            pair = (label(m.group(1)), label(m.group(2)))
            if pair in wanted:
                out[pair] = v
    return out


__all__ = [
    "HAN_RE", "KEEP_MARKER", "KEEP_RULE", "MUST_TRANSLATE_NOTE", "NO_KEEP_RULE", "SPOKEN_STYLE",
    "STYLE_EXAMPLES", "TRANSLATE_EXAMPLE", "TRANSLATE_EXAMPLE_NO_KEEP", "Message", "style_examples_text",
    "addressee_messages", "budget_text", "clean_text",
    "extract_json", "has_han",
    "looks_like_echo", "pair_key",
    "parse_id_map", "parse_label_map", "parse_relations", "parse_terms", "relation_messages",
    "retry_json_message", "shorten_messages", "single_line_messages", "term_messages", "translate_messages",
]
