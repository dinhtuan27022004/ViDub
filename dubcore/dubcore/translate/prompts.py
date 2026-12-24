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

Đọc hiểu kịch bản (docs/adr/1011): story_messages đưa cả kịch bản (hay từng phần, khi model ngữ cảnh nhỏ) và
story_merge_messages gộp các phần; khối story (ctx.story) được story_block đưa vào prompt suy người nghe,
chọn từ gọi (kèm gợi ý cách gọi, tự xưng của từng cặp), dịch và soát (không kèm gợi ý vì ma trận đã duyệt là
chuẩn).
Soát bản dịch (docs/adr/1012): review_messages đưa một cửa sổ câu kèm lời gốc, lời Việt, xưng hô, ngân sách
âm tiết và story, yêu cầu LLM chỉ trả các câu cần sửa kèm loại lỗi.
"""

from __future__ import annotations

import json
import re
import unicodedata
from typing import Any, Callable, Collection, Mapping, Sequence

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
# Câu trả lời là mảnh JSON (bị cắt giữa chừng, rào ```), không phải câu trả lời trần (docs/adr/1024).
_JSON_DEBRIS = re.compile(r"^\s*(?:```|[{\[])|[{\[]\s*\"[^\"]*\"\s*:")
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


# ---- khối story (docs/adr/1011) ----

GENDER_VI = {"male": "nam", "female": "nữ"}
AGE_VI = {"child": "trẻ em", "teen": "thiếu niên", "young_adult": "thanh niên", "adult": "trưởng thành",
          "middle_aged": "trung niên", "elderly": "cao tuổi"}
ERA_VI = {"ancient": "cổ trang", "early_modern": "cận đại", "modern": "hiện đại", "future": "tương lai",
          "fantasy": "giả tưởng"}
TONE_VI = {"formal": "trang trọng", "neutral": "bình thường", "informal": "thân mật, suồng sã"}
RELATION_VI = {"family": "gia đình", "work": "công việc", "teacher_student": "thầy trò", "friends": "bạn bè",
               "romantic": "tình cảm", "hostile": "thù địch", "strangers": "người lạ", "other": "khác"}
STORY_SUMMARY_CHARS = 300        # tóm tắt trong prompt dịch, soát, suy người nghe


def _story_relation_line(r: Mapping[str, Any], ctx: TranslateContext, hints: bool) -> str:
    a, b = str(r.get("a")), str(r.get("b"))
    text = f"- Quan hệ {ctx.name_of(a)} và {ctx.name_of(b)}: {RELATION_VI.get(str(r.get('type')), 'khác')}"
    if r.get("detail"):
        text += f" ({r['detail']})"
    if r.get("senior") in (a, b):
        text += f"; vai trên: {ctx.name_of(str(r['senior']))}"
    if r.get("formality") in TONE_VI:
        text += f"; {TONE_VI[str(r['formality'])]}"
    text += "."
    if hints:
        for x, y, call, own in ((a, b, "a_calls_b", "a_self"), (b, a, "b_calls_a", "b_self")):
            parts = []
            if r.get(call):
                parts.append(f"gọi {ctx.name_of(y)} là {_quote(str(r[call]))}")
            if r.get(own):
                parts.append(f"tự xưng {_quote(str(r[own]))}")
            if parts:
                text += f" {ctx.name_of(x)} " + ", ".join(parts) + "."
    return text


def story_block(ctx: TranslateContext, labels: Sequence[str | None] | None = None, *, hints: bool = False,
                summary_chars: int = STORY_SUMMARY_CHARS) -> list[str]:
    """Khối "Bối cảnh phim" từ ctx.story: tóm tắt, thời đại, giọng điệu, xưng hô chung, nhân vật và quan hệ.
    labels giới hạn nhân vật (và quan hệ giữa họ) theo câu trong lô; None là mọi nhân vật. hints=True kèm gợi
    ý từ gọi và tự xưng của từng cặp (chỉ dùng khi chọn từ gọi; khi dịch và soát, ma trận đã duyệt là
    chuẩn)."""
    story = ctx.story
    if not isinstance(story, Mapping):
        return []
    lines: list[str] = []
    if story.get("summary"):
        lines.append(f"- Tóm tắt: {_clip(str(story['summary']), summary_chars)}")
    meta = []
    if story.get("era") in ERA_VI:
        meta.append(f"thời đại {ERA_VI[str(story['era'])]}")
    if story.get("setting"):
        meta.append(f"bối cảnh {story['setting']}")
    if story.get("genre"):
        meta.append(f"thể loại {story['genre']}")
    if story.get("tone") in TONE_VI:
        meta.append(f"giọng điệu {TONE_VI[str(story['tone'])]}")
    if meta:
        lines.append("- " + "; ".join(meta) + ".")
    if story.get("address_style"):
        lines.append(f"- Xưng hô chung: {story['address_style']}")
    if story.get("dub_style"):
        lines.append(f"- Văn phong lồng tiếng: {story['dub_style']}")
    chars = story.get("characters") if isinstance(story.get("characters"), Mapping) else {}
    assert isinstance(chars, Mapping)
    wanted = list(dict.fromkeys(str(x) for x in (labels if labels is not None else chars)
                                if x and x != ADDRESSEE_ALL))
    for lab in wanted:
        c = chars.get(lab)
        if not isinstance(c, Mapping):
            continue
        traits = (GENDER_VI.get(str(c.get("gender"))), AGE_VI.get(str(c.get("age_group"))), c.get("role"))
        desc = ", ".join(str(x) for x in traits if x)
        line = f"- Nhân vật {ctx.name_of(lab)} ({lab})" + (f": {desc}." if desc else ".")
        if c.get("description"):
            line += f" {c['description']}"
        if c.get("speech_style"):
            line += f" Giọng nói: {c['speech_style']}"
        lines.append(line)
    keep = set(wanted)
    for r in story.get("relations") or []:
        if isinstance(r, Mapping) and r.get("a") in keep and r.get("b") in keep:
            lines.append(_story_relation_line(r, ctx, hints))
    if not lines:
        return []
    return ["Bối cảnh phim (máy tự đọc hiểu từ lời thoại, có thể chưa đúng hết):", *lines, ""]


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
# Việt hoá (docs/adr/1040): đúng nghĩa mà giữ cách nói của nước khác thì người Việt nghe vẫn lạ tai. Ví dụ tự
# đặt, không lấy từ phim thật để khỏi lệch đánh giá.
LOCALIZE_RULE = (
    "VIỆT HOÁ: đúng nghĩa chưa đủ, mỗi nước có cách nói riêng. Hãy viết như biên kịch người Việt viết thoại "
    "cho nhân vật này: với mỗi câu, tự hỏi \"người Việt ở vai này, trong tình huống này, muốn nói ý này thì "
    "buột miệng nói câu gì?\" rồi viết câu đó.\n"
    "- Câu cửa miệng, lời chào, cảm ơn, khen, động viên, từ chối, thúc giục, doạ nạt: dùng câu người Việt "
    "thật sự nói trong tình huống đó: \"I'm so proud of you\" (mẹ nói với con) → \"Con mẹ giỏi quá!\"; "
    "\"辛苦了\" → \"Vất vả cho anh rồi\".\n"
    "- Thành ngữ, nói lóng, chơi chữ, câu đùa, câu mỉa: thay bằng cách nói Việt cùng ý, cùng sắc thái; câu "
    "đùa phải còn buồn cười, câu mỉa phải còn cay. Không có cách nói tương đương thì nói thẳng ý. "
    "TUYỆT ĐỐI không dịch thành ngữ từng chữ: \"一石二鸟\" → \"Một mũi tên trúng hai đích\" (không "
    "nói \"một hòn đá hai con chim\").\n"
    "- Nghi thức, khẩu lệnh, danh xưng chức vụ (toà án, quân đội, trường học, bệnh viện, cung đình): dùng "
    "câu cố định của người Việt, không dịch từng chữ: \"Sir, yes, sir!\" → \"Rõ!\"; \"Class, stand up!\" → "
    "\"Cả lớp, đứng!\".\n"
    "- Chửi, than, bực: chửi và than như người Việt, giữ đúng độ nặng, không bỏ mất: \"Damn it, Tom!\" → "
    "\"Mẹ kiếp, Tom!\"; người đang chửi, đang quát thì không thêm \"ạ\", \"nhé\", \"hả anh\".\n"
    "- Lược đại từ như người Việt: hỏi đáp nhanh, quát, ra lệnh, nói với người thân quen thường không cần "
    "\"tôi\", \"anh\": \"Do you understand me?\" → \"Nghe rõ chưa?\". Riêng khi nói với người trên thì "
    "không nói trống không: giữ từ gọi, hoặc thêm \"dạ\", \"thưa\", \"ạ\".\n"
    "- Mỗi nhân vật một giọng: bám tuổi, nghề, tính cách và mục \"Giọng nói\" của nhân vật; lão nông, luật "
    "sư, trẻ con, dân anh chị không nói giống nhau. Giọng một người giữ nhất quán từ đầu tới cuối.\n"
    "- KHÔNG đổi câu chuyện: giữ tên người, nơi chốn, đồ vật, món ăn, tiền tệ, sự kiện của phim; không thêm "
    "ý, "
    "không thêm câu đùa hay tiếng lóng mạng, không dùng thứ chỉ Việt Nam mới có (địa danh, nhân vật, ca dao "
    "nhắc tên Việt) làm người xem thấy lạc bối cảnh."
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
    # Việt hoá (docs/adr/1040): đổi hẳn cách nói, không chỉ đổi chữ.
    ("Tell me about it. My boss is a nightmare.", "Hãy kể cho tôi về nó. Sếp của tôi là một cơn ác mộng.",
     "Còn phải nói! Sếp tôi mới gọi là ác ôn."),
    ("You think you can just waltz in here?", "Anh nghĩ anh có thể cứ thế bước vào đây sao?",
     "Tưởng đây là cái chợ chắc?"),
    ("少跟我来这套！", "Bớt đến với tôi bộ này đi!", "Đừng có giở trò với tôi!"),
    ("你行你上啊。", "Anh được thì anh lên đi.", "Giỏi thì làm đi!"),
)


# Lời gốc là chữ máy nghe chép (ASR), không phải kịch bản (docs/adr/1024): LLM phải đoán lời thật khi chữ
# chép nhầm đồng âm, gần âm làm câu vô nghĩa, thay vì dịch nguyên chữ sai. Ví dụ tự đặt, không lấy từ phim
# thật để khỏi lệch đánh giá.
ASR_NOTE = (
    "Lời gốc do máy nghe rồi chép lại (ASR), không phải kịch bản: hay chép nhầm chữ đồng âm hoặc gần âm, "
    "sót hay thừa chữ, ngắt câu và đặt dấu câu sai. Vì vậy:\n"
    "- Đọc hết cả đoạn (câu cần dịch và câu ngữ cảnh) để hiểu chuyện gì đang xảy ra, ai đang làm gì với ai, "
    "rồi mới dịch từng câu.\n"
    "- Chữ hay cụm từ vô nghĩa, lạc ngữ cảnh hoặc làm câu trái mạch truyện thì gần như chắc là chép nhầm: "
    "đoán lời thật sự được nói (đọc gần giống, hợp mạch và hợp vai người nói) rồi dịch theo lời đó; không "
    "dịch nguyên chữ chép nhầm, không bịa thêm ý.\n"
    "- Ví dụ: \"He's a real pain in the next\" là \"pain in the neck\" → \"Hắn đúng là của nợ\"; "
    "\"这个人很有新机\" là \"心机\" → \"Người này thâm lắm\".\n"
)
ZH_ASR_NOTE = (
    "- Phim tiếng Trung có thể nói tiếng Phổ thông hoặc tiếng Quảng Đông (phim Hồng Kông). Máy hay chép "
    "tiếng Quảng Đông thành chữ Hán gần âm hoặc lẫn từ Quảng với Phổ thông: hiểu theo nghĩa tiếng Quảng "
    "(唔 = 不, 係 = 是, 嘅 = 的, 佢 = 他, 咁 = 这么, 冇 = 没有, 喺 = 在, 嚟 = 来, 睇 = 看, 畀/俾 = 给, "
    "咪 = 别 hoặc 不就是), kể cả khi chữ chép ra trông như tiếng Phổ thông.\n"
)


def asr_note(src_lang: str) -> str:
    """Khối nhắc lời gốc là chữ ASR (docs/adr/1024); tiếng Trung thêm phần tiếng Quảng Đông."""
    return ASR_NOTE + (ZH_ASR_NOTE if src_lang == "zh" else "")


# Thứ tự ưu tiên khi dịch (docs/adr/1024): model hay lấp đủ âm tiết bằng tiểu từ mà bỏ ý của câu gốc.
PRIORITY_RULE = (
    "Thứ tự ưu tiên khi phải chọn: (1) đúng và ĐỦ các ý của câu gốc (ai làm gì, điều kiện, mức độ, lời "
    "hứa, lời doạ); (2) đúng xưng hô; (3) vừa số âm tiết; (4) văn nói tự nhiên. Đủ ý là đủ Ý, không phải đủ "
    "chữ: cách nói Việt ngắn hơn mà người nghe hiểu cùng một ý là đạt cả bốn. Tiểu từ cuối câu và từ đệm "
    "(nha, đó, nhé, đấy) chỉ thêm khi đã đủ ý mà còn dư âm tiết."
)
# Ngân sách chật: nói gọn mà vẫn đủ ý chính, không bỏ ý cho vừa (docs/adr/1024).
COMPACT_RULE = (
    "Ngân sách chật thì nói gọn mà vẫn ĐỦ Ý CHÍNH (bỏ chủ ngữ, từ đệm, chọn từ ngắn, gộp ý), không bỏ ý "
    "chính cho vừa: \"Considering how rich you are, why are you so stingy?\" trong 5 âm tiết → "
    "\"Giàu thế mà keo vậy?\"."
)


def style_examples_text() -> str:
    """Khối ví dụ văn nói: "- Gốc: ... | Tránh: ... | Nên: ..."."""
    lines = ["Ví dụ văn nói (chỉ bản \"Nên\" là cách dịch đúng):"]
    lines += [f"- Gốc: {src} | Tránh: {stiff} | Nên: {good}" for src, stiff, good in STYLE_EXAMPLES]
    return "\n".join(lines)


# Câu ví dụ ngân sách chật mà vẫn đủ ý (đến sếp, im miệng, hiểu chưa), bỏ từ đệm "Listen" (docs/adr/1024).
EXAMPLE_COMPACT_ITEM = (
    "[10] Người nói: Hùng (tự xưng: anh). Người nghe: Mai (gọi là: em). Nhắm 8 âm tiết (tối đa 8).\n"
    "Lời gốc: Listen, when the boss gets here, you keep your mouth shut, got it?\n"
)
EXAMPLE_COMPACT_ANSWER = "\"10\": \"Sếp tới thì em im miệng, nghe chưa?\""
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
    + EXAMPLE_COMPACT_ITEM +
    "Trả lời: {\"7\": \"Cả đêm qua anh đi đâu vậy?\", \"8\": \"Anh đi làm mà.\", \"9\": \"<GIỮ>\", "
    + EXAMPLE_COMPACT_ANSWER + "}"
)
TRANSLATE_EXAMPLE_NO_KEEP = (
    "Ví dụ:\n"
    "Câu cần dịch:\n"
    "[7] Người nói: Mai (tự xưng: em). Người nghe: Hùng (gọi là: anh). Khoảng 6–8 âm tiết (tối đa 8).\n"
    "Lời gốc: Where have you been all night?\n"
    "[8] Người nói: Hùng (tự xưng: anh). Người nghe: Mai (gọi là: em). Khoảng 4–5 âm tiết (tối đa 5).\n"
    "Lời gốc: I was at work.\n"
    + EXAMPLE_COMPACT_ITEM +
    "Trả lời: {\"7\": \"Cả đêm qua anh đi đâu vậy?\", \"8\": \"Anh đi làm mà.\", "
    + EXAMPLE_COMPACT_ANSWER + "}"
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
                   r"|người nói\s*:|người nghe\s*:|lời gốc\s*:|câu cần dịch|lời việt hiện tại"
                   r"|lời việt\s*(?:\([^)]*\))?\s*:|\(không sửa|câu cần soát", re.IGNORECASE)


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
        + asr_note(src_lang)
        + SPOKEN_STYLE + "\n" + LOCALIZE_RULE + "\n"
        "Quy tắc:\n"
        "1. Chỉ dịch các câu ở mục \"Câu cần dịch\"; câu ngữ cảnh chỉ để hiểu mạch truyện.\n"
        "2. Mỗi câu ghi người nói, người nghe và cách xưng hô: đã gọi người nghe thì ĐÚNG bằng từ sau "
        "\"gọi là\", đã tự xưng thì ĐÚNG bằng từ sau \"tự xưng\"; không thay bằng đại từ khác (bạn, cậu, "
        "mày, "
        "tôi...). Không bắt buộc câu nào cũng phải có từ xưng hô: câu gốc có \"you\", \"你\" mà tiếng Việt "
        "nói trống nghe thuận hơn thì lược, đừng nhét từ gọi vào cho đủ. Câu hô theo nghi thức dùng danh "
        "xưng "
        "cố định của nghi thức đó thay cho từ gọi.\n"
        "3. Độ dài tính bằng ÂM TIẾT: mỗi tiếng tiếng Việt là một âm tiết, số đọc thành chữ (\"19\" là "
        "\"mười chín\", 2 âm tiết), dấu câu không tính. Mỗi câu ghi số âm tiết nên nhắm tới (đọc vừa khít "
        "thời gian nhân vật nói) và khoảng được phép: cố viết ĐÚNG hoặc sát con số nhắm tới để lời Việt dài "
        "bằng lời gốc, không ngắn hơn nhiều; TUYỆT ĐỐI không vượt quá số âm tiết tối đa. Muốn dài hơn thì "
        "chọn cách nói đầy đủ, tự nhiên hơn, không thêm thông tin mới, không "
        "thêm từ đệm vô nghĩa. " + COMPACT_RULE + "\n" + PRIORITY_RULE + "\n"
        "4. Giữ đúng thuật ngữ và tên nhân vật đã cho.\n"
        "5. Không để lại chữ Hán, không phiên âm, không giải thích, không ghi chú.\n"
        "6. Chỉ trả về một đối tượng JSON, khoá là mã câu, giá trị là câu thoại tiếng Việt đã dịch. Không "
        "chép lại phần mô tả (Người nói, Người nghe, tự xưng, gọi là, Khoảng ... âm tiết).\n"
        + (KEEP_RULE if ctx.allow_keep else NO_KEEP_RULE)
        + style_examples_text() + "\n"
        + (TRANSLATE_EXAMPLE if ctx.allow_keep else TRANSLATE_EXAMPLE_NO_KEEP)
    )
    if ctx.strict_address:
        system += ("\nLần dịch trước dùng sai cách xưng hô. Lần này không dùng từ gọi hay từ tự xưng nào "
                   "khác "
                   "từ được ghi cho từng câu.")
    texts = [it.text for it in items] + [ln["text"] for ln in [*ctx.before, *ctx.after]]
    user: list[str] = []
    user += _glossary_block(_glossary_list(glossary), texts)
    user += _names_block(ctx, [it.speaker for it in items] + [it.addressee for it in items])
    user += story_block(ctx, [it.speaker for it in items] + [it.addressee for it in items])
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
                must.append(f"nếu gọi người nghe thì gọi là {_quote(it.address_term)}")
            if it.self_term:
                must.append(f"nếu tự xưng thì xưng là {_quote(it.self_term)}")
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
        "mà, thôi). Rút gọn bằng cách nói Việt ngắn hơn cho cùng ý (lược đại từ, dùng câu cửa miệng), không "
        "bỏ câu chửi hay sắc thái mỉa, giận, đùa.\n"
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
    user = [*story_block(ctx, list(speakers)),
            "Nhân vật:", *[f"- {_speaker_desc(lab, ctx)}" for lab in speakers], "",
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
        "Khoá \"self\" ghi từ tự xưng chung của từng nhân vật (tôi, ta, anh, em, con, bố, mẹ, tớ, tao...): "
        "chỉ chọn khác \"tôi\" khi nhân vật xưng như vậy với hầu hết người nghe (ví dụ cổ trang \"ta\", trẻ "
        "con nói với người lớn \"con\"); không chắc thì \"tôi\".\n"
        "Từ gọi và từ tự xưng của một người phải đi thành cặp người Việt thật sự dùng: gọi \"mày\" thì xưng "
        "\"tao\"; gọi \"cậu\" thì xưng \"tớ\" hoặc \"tôi\"; gọi \"ngươi\" thì xưng \"ta\"; gọi \"con\" thì "
        "xưng "
        "\"bố\", \"mẹ\"; nam gọi người yêu là \"em\" thì xưng \"anh\". Không có kiểu \"tôi – mày\". Mỗi "
        "nhân vật "
        "chỉ có MỘT từ tự xưng, nên từ gọi chọn cho mọi người nghe của họ phải đi được với từ đó.\n"
        "Có phần \"Bối cảnh phim\" thì dựa vào thời đại, vai vế và gợi ý cách gọi trong đó (cổ trang dùng "
        "\"ta\", \"ngươi\", \"huynh\", \"muội\"...; hiện đại dùng \"tôi\", \"anh\", \"em\"...).\n"
        "Chỉ trả về một đối tượng JSON, khoá dạng \"SPK_0->SPK_1\", giá trị là từ gọi, ví dụ "
        "{\"SPK_0->SPK_1\": \"anh\", \"SPK_1->all\": \"mọi người\", "
        "\"self\": {\"SPK_0\": \"tôi\", \"SPK_1\": \"em\"}}."
    )
    age = {"older": "lớn tuổi", "younger": "trẻ hơn", "peer": "ngang hàng"}
    role = {"superior": "cấp trên", "subordinate": "cấp dưới", "peer": "ngang hàng"}
    gender = {"male": "nam", "female": "nữ"}
    user = [*story_block(ctx, list(relation), hints=True, summary_chars=400), "Nhân vật:"]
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
    selfs = ", ".join(json.dumps(lab) for lab in relation)
    user += ["", f"Trả về JSON với đủ các khoá: {keys}; và khoá \"self\" cho {selfs}."]
    return [{"role": "system", "content": system}, {"role": "user", "content": "\n".join(user)}]


def single_line_messages(item: TranslateItem, src_lang: str, glossary: Sequence[tuple[str, str]],
                         ctx: TranslateContext | None = None) -> list[Message]:
    """Dịch riêng một câu khi lô không đọc được (vẫn yêu cầu JSON nhưng chấp nhận câu trả lời trần)."""
    return translate_messages([item], src_lang, glossary, ctx)


# ---- đọc hiểu kịch bản (docs/adr/1011) ----

STORY_SCHEMA = (
    '{"summary": "...", "setting": "...", "genre": "...", "era": "modern", "tone": "informal", '
    '"address_style": "...", "dub_style": "...", "characters": {"SPK_0": {"name": "Hùng", "gender": "male", '
    '"age_group": "adult", "role": "cảnh sát", "description": "...", "speech_style": "..."}, '
    '"SPK_1": {"name": null, "gender": "female", "age_group": "teen", "role": null, "description": "...", '
    '"speech_style": "..."}}, '
    '"relations": [{"a": "SPK_0", "b": "SPK_1", "type": "family", "detail": "anh em ruột", '
    '"senior": "SPK_0", "formality": "informal", "a_calls_b": "em", "b_calls_a": "anh", "a_self": "anh", '
    '"b_self": "em"}]}'
)
STORY_FIELDS = (
    "- summary: tóm tắt nội dung bằng tiếng Việt, tối đa 3 câu.\n"
    "- setting: nơi chốn, thời điểm (ngắn); genre: thể loại; era: \"ancient\" (cổ trang, cung đình, kiếm "
    "hiệp), \"early_modern\" (cận đại), \"modern\" (hiện đại), \"future\" (tương lai, viễn tưởng), "
    "\"fantasy\" (giả tưởng) hoặc null; tone: \"formal\", \"neutral\" hoặc \"informal\".\n"
    "- address_style: một câu gợi ý cách xưng hô tiếng Việt chung hợp bối cảnh (cổ trang: \"ta – ngươi\", "
    "\"thần – bệ hạ\"; hiện đại thân mật: \"tớ – cậu\", \"anh – em\").\n"
    "- dub_style: 1–2 câu dặn người viết lời Việt: phim kiểu này người Việt lồng tiếng thì nói giọng gì, "
    "dùng "
    "lớp từ nào, tránh gì, câu đùa hay câu chửi xử lý ra sao (ví dụ \"Hài đường phố: nói nhanh, đốp chát, "
    "chửi "
    "tục nhẹ; tránh lời sách vở\"); kể cả câu nghi thức người Việt quen dùng trong bối cảnh đó nếu có.\n"
    "- characters: MỖI nhãn SPK_n một mục: name (tên nhân vật như người khác gọi trong lời thoại; tên tiếng "
    "Trung viết theo âm Hán Việt, tên phương Tây giữ nguyên; null nếu lời thoại không nhắc tên), gender "
    "(\"male\", \"female\" hoặc null; dựa vào đại từ he/she, him/her, 他/她, danh xưng Mr./Mrs./Miss, "
    "先生/小姐/哥/姐 và cách người khác gọi), age_group (\"child\", \"teen\", \"young_adult\", \"adult\", "
    "\"middle_aged\", \"elderly\" hoặc null), role (nghề nghiệp hay vai trò, ngắn), description (tối đa 20 "
    "từ tiếng Việt), speech_style (tối đa 20 từ: nếu là người Việt thì nhân vật này nói thế nào: nhịp câu, "
    "lớp "
    "từ, hay đệm từ gì, chửi hay lễ phép; suy từ lời thoại, ví dụ \"cộc lốc, hay nạt, chửi thề\", \"lễ phép, "
    "rào đón, hay dạ thưa\").\n"
    "- relations: mỗi cặp nhân vật có nói chuyện với nhau: a, b (nhãn), type (\"family\", \"work\", "
    "\"teacher_student\", \"friends\", \"romantic\", \"hostile\", \"strangers\", \"other\"), detail (ngắn, "
    "ví dụ \"cha con\", \"sếp và nhân viên\"), senior (nhãn người vai trên: lớn tuổi hơn, bề trên trong nhà, "
    "cấp trên, thầy; null nếu ngang hàng hay không rõ), formality (\"formal\", \"neutral\", \"informal\"), "
    "a_calls_b và b_calls_a (từ xưng hô tiếng Việt a dùng gọi b và b gọi a, ví dụ \"bố\", \"con\", "
    "\"anh\", \"em\", \"sếp\", \"ngươi\"; không dùng tên riêng), a_self và b_self (từ a tự xưng khi nói "
    "với b và ngược lại, ví dụ \"bố\", \"con\", \"tôi\", \"ta\").\n"
    "Không có bằng chứng thì để null, không đoán bừa. Giá trị mã (era, tone, gender, age_group, type, "
    "formality, senior) giữ đúng tiếng Anh như trên; chữ còn lại bằng tiếng Việt, không chữ Hán."
)
# Gợi ý suy luận cho đọc hiểu kịch bản (docs/adr/1024): giới tính theo cao độ giọng hay sai, thời đại suy từ
# chứng cứ trong lời thoại chứ không mặc định hiện đại.
STORY_HINTS = (
    "Lưu ý khi đọc hiểu:\n"
    "- Giới tính ghi kèm nhãn là máy đoán theo giọng, có thể sai với giọng the thé, giọng diễn hài, "
    "người già, trẻ con: lời thoại có bằng chứng (cách xưng gọi, danh xưng, đại từ) thì theo lời "
    "thoại; không có thì tóm tắt và mô tả không khẳng định giới tính.\n"
    "- era suy từ chứng cứ trong lời thoại (chức danh, xưng hô, đồ vật, tiền tệ, nghề nghiệp, cách nói cổ "
    "như 公子, 大人, 老爷, 银两, 在下, 本官, \"my lord\", \"sire\"), không mặc định \"modern\"; không đủ "
    "chứng cứ thì null.\n"
    "- Tóm tắt nêu tình huống và mục đích của nhân vật (đang lừa ai, đang bán gì, đang cãi nhau vì sao), "
    "không chỉ thuật lại câu chữ.\n"
)


def story_messages(lines: Sequence[str], speakers: Sequence[str], src_lang: str,
                   ctx: TranslateContext | None = None, pairs: Sequence[tuple[tuple[str, str], int]] = (),
                   part: tuple[int, int] | None = None) -> list[Message]:
    """Prompt đọc hiểu kịch bản: lines là "[12] SPK_0: lời gốc" theo thời gian (cả phim, hay phần k/n khi
    part=(k, n)); pairs là các cặp đổi lượt nhiều nhất (dubcore.translate.story.talking_pairs)."""
    ctx = ctx or TranslateContext()
    system = (
        f"Bạn là biên kịch phụ trách lồng tiếng Việt. Bạn đọc lời thoại {lang_name(src_lang)} của một phim "
        "(theo thứ tự thời gian, mỗi dòng \"[mã câu] SPK_n: lời\") để hiểu nội dung, nhân vật và vai vế giữa "
        "họ, phục vụ việc chọn cách xưng hô tiếng Việt. Nhãn SPK_n do máy tách giọng nên đôi khi nhầm vài "
        "câu.\n" + asr_note(src_lang) + STORY_HINTS + "Cần trả:\n" + STORY_FIELDS + "\n"
        "Chỉ trả về một đối tượng JSON đúng mẫu:\n" + STORY_SCHEMA
    )
    if part is not None and part[1] > 1:
        system += (f"\nĐây là phần {part[0]}/{part[1]} của phim: chỉ ghi những gì suy ra được từ phần này "
                   "(nhân vật không xuất hiện trong phần này thì bỏ qua).")
    user = ["Nhân vật (giới tính máy đoán theo giọng, có thể sai):",
            *[f"- {_speaker_desc(lab, ctx)}" for lab in speakers], ""]
    if pairs:
        joined = "; ".join(f"{a} – {b} ({n} lượt)" for (a, b), n in pairs)
        user += [f"Các cặp đối đáp nhiều nhất: {joined}", ""]
    head = f"Lời thoại ({lang_name(src_lang)})"
    if part is not None and part[1] > 1:
        head += f", phần {part[0]}/{part[1]}"
    user += [head + ":", *lines, ""]
    user.append("Trả về JSON với \"characters\" cho các nhãn: " + ", ".join(speakers) + ".")
    return [{"role": "system", "content": system}, {"role": "user", "content": "\n".join(user)}]


def story_merge_messages(parts: Sequence[str], speakers: Sequence[str], src_lang: str,
                         ctx: TranslateContext | None = None) -> list[Message]:
    """Prompt gộp ghi chép đọc hiểu của từng phần (JSON của story_messages, theo thứ tự) thành một bản."""
    ctx = ctx or TranslateContext()
    system = (
        "Bạn là biên kịch phụ trách lồng tiếng Việt. Dưới đây là ghi chép đọc hiểu từng phần (theo thứ tự "
        f"thời gian) của cùng một phim {lang_name(src_lang)}. Gộp thành MỘT bản cho cả phim: summary tóm tắt "
        "cả phim (tối đa 3 câu); mỗi nhân vật giữ thông tin có nhiều bằng chứng nhất (tên, giới tính có ở "
        "phần nào thì giữ); gộp quan hệ của cùng một cặp; các phần mâu thuẫn thì tin phần có bằng chứng rõ "
        "hơn, không chắc thì null.\nCác trường:\n" + STORY_FIELDS + "\n"
        "Chỉ trả về một đối tượng JSON đúng mẫu:\n" + STORY_SCHEMA
    )
    user = ["Nhân vật:", *[f"- {_speaker_desc(lab, ctx)}" for lab in speakers], ""]
    for k, part in enumerate(parts, 1):
        user += [f"Phần {k}/{len(parts)}:", part, ""]
    user.append("Trả về JSON với \"characters\" cho các nhãn: " + ", ".join(speakers) + ".")
    return [{"role": "system", "content": system}, {"role": "user", "content": "\n".join(user)}]


# ---- soát bản dịch (docs/adr/1012) ----

REVIEW_RULES = (
    "Sửa mọi câu thuộc một trong các loại sau (ghi mã ở \"category\"):\n"
    "- \"meaning\": sai nghĩa, hiểu nhầm ý, nhầm chủ thể hay đối tượng, sai thì, sai phủ định;\n"
    "- \"address\": sai xưng hô: không gọi người nghe bằng từ đã ghi sau \"gọi là\", không tự xưng bằng từ "
    "sau \"tự xưng\", nhầm ngôi;\n"
    "- \"omission\": sót ý quan trọng của câu gốc hoặc thêm ý không có trong câu gốc;\n"
    "- \"terminology\": sai tên riêng, tên nhân vật hay thuật ngữ đã cho;\n"
    "- \"naturalness\": câu còn mùi dịch: người Việt ở vai đó, tình huống đó không ai nói vậy. Gồm: bê cấu "
    "trúc hay thành ngữ nước ngoài, dịch mặt chữ câu cửa miệng và câu nghi thức, câu đùa mất buồn cười, câu "
    "chửi bị bỏ hoặc làm nhẹ, nhét từ gọi vào chỗ người Việt không ai gọi, "
    "đang giận mà thêm tiểu từ ngọt, nói trống không với người trên, lệch giọng nhân vật, sai ngữ pháp.\n"
    "Quy tắc:\n"
    "1. Nhẩm đọc to TỪNG câu như diễn viên lồng tiếng: nghe như người Việt nói thật và ăn khớp với câu đối "
    "đáp "
    "trước nó thì KHÔNG đưa vào câu trả lời; nghe ra là phim dịch thì sửa. Đọc theo từng cặp hỏi "
    "đáp: câu đáp phải bắt đúng câu hỏi, nhân vật nhại lại hay gằn lại lời nhau thì lời Việt cũng nhại, gằn "
    "như vậy. Không đổi câu đã thuận miệng chỉ vì "
    "thích chữ khác.\n"
    "2. Bản sửa giữ đúng từ gọi người nghe và từ tự xưng đã ghi cho câu, giữ văn nói đời thường, KHÔNG vượt "
    "số âm tiết tối đa và nên nằm trong khoảng âm tiết đã ghi (mỗi tiếng là một âm tiết, số đọc thành chữ); "
    "bản sửa dài quá tối đa sẽ bị bỏ. " + COMPACT_RULE + "\n"
    "Lời Việt dịch theo đúng chữ chép nhầm của lời gốc (ra câu vô nghĩa hay trái mạch truyện) là lỗi "
    "\"meaning\": sửa theo lời thật sự được nói.\n"
    "3. Không sửa câu ghi \"(không sửa)\"; câu ngữ cảnh chỉ để hiểu mạch.\n"
    "4. Lời Việt sửa không có chữ Hán, không giải thích, không chép phần mô tả (Người nói, Lời gốc...).\n"
    "5. Chỉ trả về một đối tượng JSON: {\"corrections\": [{\"id\": 12, \"category\": \"meaning\", "
    "\"vi\": \"lời Việt đã sửa\", \"note\": \"lý do ngắn bằng tiếng Việt\"}]}; không có câu nào cần sửa thì "
    "{\"corrections\": []}."
)


def review_messages(items: Sequence[TranslateItem], current_vi: Sequence[str | None], src_lang: str,
                    glossary: Sequence[tuple[str, str]] = (), ctx: TranslateContext | None = None,
                    fixed: Collection[int] = ()) -> list[Message]:
    """Prompt soát một cửa sổ câu: mỗi câu ghi người nói, người nghe, xưng hô, ngân sách âm tiết, lời gốc và
    lời Việt hiện tại; câu có id trong fixed (người dùng đã sửa, giữ tiếng gốc, đã soát) ghi "(không sửa)"."""
    ctx = ctx or TranslateContext()
    system = (
        "Bạn là biên kịch lồng tiếng người Việt, nhận bản dịch nháp lời thoại phim từ "
        f"{lang_name(src_lang)} và chốt lời cho diễn viên đọc. Bản nháp thường đúng nghĩa nhưng còn cách "
        "nói của "
        "nước ngoài. Làm hai việc: (A) sửa chỗ sai so với lời gốc; (B) viết lại câu còn mùi dịch thành câu "
        "người "
        "Việt thật sự nói. Đọc lời gốc và lời Việt của từng câu trong đoạn, đối chiếu với bối cảnh phim, "
        "giọng "
        "nói của nhân vật và câu trước, câu sau.\n"
        + asr_note(src_lang) + REVIEW_RULES + "\n" + SPOKEN_STYLE + "\n" + LOCALIZE_RULE
    )
    texts = [it.text for it in items] + [v or "" for v in current_vi]
    user: list[str] = []
    user += _glossary_block(_glossary_list(glossary), texts)
    user += _names_block(ctx, [it.speaker for it in items] + [it.addressee for it in items])
    user += story_block(ctx, [it.speaker for it in items] + [it.addressee for it in items])
    user += _context_block("Ngữ cảnh trước:", ctx.before, ctx)
    user.append("Đoạn cần soát (theo thứ tự thời gian):")
    frozen = set(fixed)
    for it, vi in zip(items, current_vi):
        mark = " (không sửa)" if it.id in frozen else ""
        head = f"[{it.id}]{mark} {_speaker_line(it, ctx)}."
        budget = budget_text(it)
        if budget and not mark:
            head += f" {budget}"
        user.append(head)
        user.append(f"Lời gốc: {it.text}")
        if isinstance(vi, str) and vi.strip():
            size = f" ({count_syllables(vi)} âm tiết)" if it.max_syllables and not mark else ""
            user.append(f"Lời Việt{size}: {vi}")
        else:
            user.append("Lời Việt: (giữ tiếng gốc, không lồng tiếng)")
    user.append("")
    user += _context_block("Ngữ cảnh sau:", ctx.after, ctx)
    user += _notes_block(ctx)
    editable = [it.id for it in items if it.id not in frozen]
    user.append("Chỉ được sửa các câu: " + ", ".join(str(x) for x in editable) + ". Trả về JSON "
                "{\"corrections\": [...]} (danh sách rỗng nếu không câu nào cần sửa).")
    return [{"role": "system", "content": system}, {"role": "user", "content": "\n".join(user).strip()}]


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


def seg_id_of(key: Any) -> int | None:
    """Mã câu LLM trả (12, "12", "seg_00012", "[12]") -> 12; sai dạng thì None."""
    return _id_of(key)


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
        if plain and not _JSON_DEBRIS.search(plain):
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


def parse_self_terms(text: str, speakers: Sequence[str]) -> dict[str, str]:
    """Khoá "self" của câu trả lời từ gọi -> {SPK_n: từ tự xưng thô}; không có thì {}."""
    data = extract_json(text)
    raw = data.get("self") if isinstance(data, dict) else None
    if not isinstance(raw, Mapping):
        return {}
    wanted = {s.upper(): s for s in speakers}
    out: dict[str, str] = {}
    for k, v in raw.items():
        label = wanted.get(str(k).strip().upper())
        if label and isinstance(v, str) and v.strip():
            out[label] = v
    return out


__all__ = [
    "HAN_RE", "KEEP_MARKER", "KEEP_RULE", "LOCALIZE_RULE", "MUST_TRANSLATE_NOTE", "NO_KEEP_RULE",
    "SPOKEN_STYLE",
    "STYLE_EXAMPLES", "TRANSLATE_EXAMPLE", "TRANSLATE_EXAMPLE_NO_KEEP", "Message", "style_examples_text",
    "addressee_messages", "budget_text", "clean_text",
    "extract_json", "has_han",
    "looks_like_echo", "pair_key",
    "parse_id_map", "parse_label_map", "parse_relations", "parse_self_terms", "parse_terms",
    "relation_messages", "retry_json_message", "review_messages", "seg_id_of", "shorten_messages",
    "single_line_messages", "story_block", "story_merge_messages", "story_messages", "term_messages",
    "translate_messages",
]
