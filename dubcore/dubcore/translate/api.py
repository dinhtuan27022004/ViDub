"""Hợp đồng dịch nhìn từ khâu translate: giao diện adapter dịch, ngữ cảnh xưng hô và ngữ cảnh của một lô.

Giao diện adapter là của code khung (dubcore.core.interfaces, ưu tiên hơn Hợp đồng API theo
docs/dev/conventions.md): ``Translator.translate(items, src_lang, glossary, progress)`` với TranslateItem
dataclass, glossary là cặp (src, vi); ``AddressSuggester`` (qwen25_hf, qwen25_gguf) thêm
``suggest_address`` và ``shorten``. Module này bổ sung phần mà mục "Giao diện nội bộ" mô tả nhưng code khung
chưa có chỗ truyền (docs/adr/0170):

- ``AddressCtx``: ngữ cảnh xưng hô của một câu lấy từ ma trận đã duyệt (TypedDict như Hợp đồng API, nhân
  vật ghi bằng nhãn SPK_n của job.json, khoá là "id" số của câu).
- ``TranslateContext``: câu trước/sau của lô (kèm lời Việt đã có), tên và quan hệ nhân vật, gợi ý của
  người dùng, cờ nhắc rõ xưng hô. Khâu chỉ truyền khi ``capabilities.uses_context`` là True, bằng tham số
  từ khoá ``context=`` của translate, shorten và suggest_address; adapter không có ngữ cảnh (nllb200) nhận
  đúng lời gọi của code khung.
- ``generate(prompt, max_new_tokens)`` của Hợp đồng API là lời gọi tự do, có ở ChatTranslator
  (dubcore.translate.llm) nhưng khâu không cần tới.
- ``StoryReader.read_story`` (docs/adr/1011) và ``TranslationReviewer.review`` (docs/adr/1012): hai việc chỉ
  adapter có LLM làm được (ChatTranslator, mock); khâu kiểm bằng isinstance và bỏ qua với adapter không có
  (nllb200).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Collection, Mapping, Protocol, Sequence, TypedDict, runtime_checkable

from dubcore.core.interfaces import (
    AddressSuggester,
    AddressSuggestion,
    ProgressFn,
    TranslateCapabilities,
    TranslateItem,
    Translator,
)

ADDRESSEE_ALL = "all"              # người nghe là Cả nhóm
DEFAULT_SELF_TERM = "tôi"          # tự xưng mặc định (mục Giao diện nội bộ, suggest_address)
DEFAULT_GROUP_TERM = "mọi người"   # từ gọi mặc định khi nói với cả nhóm
SOURCE_LANGS = ("en", "zh")
LANG_NAMES = {"en": "tiếng Anh", "zh": "tiếng Trung", "vi": "tiếng Việt"}


class AddressCtx(TypedDict):
    speaker: str            # "SPK_0" (nhãn trong job.json; id API là spk_0)
    addressee: str          # "SPK_1" hoặc "all" (Cả nhóm)
    term: str | None        # từ người nói gọi người nghe, ví dụ "anh"; None khi ô "—"
    self_term: str          # từ tự xưng của người nói, mặc định "tôi"


class ContextLine(TypedDict):
    """Một câu ngữ cảnh (không dịch) đưa vào prompt."""

    id: int
    speaker: str | None
    text: str
    vi: str | None


class SpeakerInfo(TypedDict, total=False):
    """Thông tin nhân vật cho prompt: tên đã đặt, giới tính đoán theo cao độ, quan hệ đã suy ra."""

    name: str
    gender: str | None
    relation: dict[str, Any] | None


@dataclass
class TranslateContext:
    """Ngữ cảnh mở rộng của một lời gọi adapter (tham số từ khoá context=, docs/adr/0170)."""

    before: list[ContextLine] = field(default_factory=list)   # tối đa N câu ngay trước lô, theo thời gian
    after: list[ContextLine] = field(default_factory=list)    # tối đa N câu ngay sau lô
    names: dict[str, str] = field(default_factory=dict)       # "SPK_0" -> "Lão Trương"
    speakers: dict[str, SpeakerInfo] = field(default_factory=dict)
    hint: str | None = None            # gợi ý của POST .../retranslate (nút "Dịch giúp tôi" không gửi)
    strict_address: bool = False       # dịch lại sau khi hậu kiểm lệch: nhắc rõ từ gọi và tự xưng
    window: int = 8                    # address_suggest: số câu mỗi cửa sổ khi suy người nghe
    notes: list[str] = field(default_factory=list)            # yêu cầu thêm bằng lời, ví dụ "dịch ngắn hơn"
    glossary: list[tuple[str, str]] = field(default_factory=list)  # cho shorten; translate nhận riêng
    # Cho phép LLM trả "<GIỮ>" (câu chỉ là âm thanh, giữ tiếng gốc; docs/adr/0997). Khâu translate bật; tác vụ
    # retranslate tắt vì người dùng đã yêu cầu dịch câu đó.
    allow_keep: bool = True
    # Khối story của job.json (tóm tắt, nhân vật, vai vế) do LLM đọc hiểu cả kịch bản (docs/adr/1011);
    # None khi chưa có hay đã cũ. Prompt dịch, soát, suy người nghe và chọn từ gọi đọc khối này.
    story: dict[str, Any] | None = None

    def name_of(self, label: str | None) -> str:
        if label is None:
            return "Không rõ"
        if label == ADDRESSEE_ALL:
            return "cả nhóm"
        return self.names.get(label) or str((self.speakers.get(label) or {}).get("name") or label)


@runtime_checkable
class ContextTranslator(Translator, Protocol):
    """Adapter dịch có capabilities.uses_context=True: nhận thêm context= (ChatTranslator của
    dubcore.translate.llm và adapter mock cài sẵn)."""

    def translate(self, items: Sequence[TranslateItem], src_lang: str,
                  glossary: Sequence[tuple[str, str]], progress: ProgressFn, *,
                  context: TranslateContext | None = None) -> list[str]: ...


@runtime_checkable
class GenerativeTranslator(Protocol):
    """generate(prompt, max_new_tokens) của Hợp đồng API: lời gọi tự do của adapter LLM."""

    def generate(self, prompt: str, max_new_tokens: int = 512) -> str: ...


@runtime_checkable
class StoryReader(Protocol):
    """Adapter đọc hiểu cả kịch bản (docs/adr/1011): items là mọi câu theo thời gian, speakers là các nhãn
    SPK_n. Trả khối story thô (summary, setting, genre, era, tone, address_style, characters, relations) hoặc
    None khi không đọc được; khâu làm sạch bằng dubcore.translate.story.clean_story."""

    def read_story(self, items: Sequence[TranslateItem], speakers: Sequence[str], src_lang: str,
                   progress: ProgressFn, *, context: TranslateContext | None = None
                   ) -> dict[str, Any] | None: ...


@runtime_checkable
class TranslationReviewer(Protocol):
    """Adapter soát lại bản dịch (docs/adr/1012): items và current_vi là một cửa sổ câu theo thời gian, câu
    có id trong fixed chỉ để làm ngữ cảnh. Trả danh sách bản sửa thô [{"id", "vi", "category", "note"}];
    khâu kiểm từng bản sửa (dubcore.translate.review.validate_correction) trước khi nhận."""

    def review(self, items: Sequence[TranslateItem], current_vi: Sequence[str | None], src_lang: str,
               progress: ProgressFn, *, context: TranslateContext | None = None,
               fixed: Collection[int] = ()) -> list[dict[str, Any]]: ...


def is_story_reader(translator: Any) -> bool:
    """Adapter có read_story (ChatTranslator, mock); nllb200 là False."""
    return translator is not None and isinstance(translator, StoryReader)


def is_reviewer(translator: Any) -> bool:
    """Adapter có review (ChatTranslator, mock); nllb200 là False."""
    return translator is not None and isinstance(translator, TranslationReviewer)


def capabilities_of(translator: Any) -> TranslateCapabilities:
    caps = getattr(translator, "capabilities", None)
    if isinstance(caps, TranslateCapabilities):
        return caps
    # Adapter tự viết capabilities khác kiểu: đọc theo tên thuộc tính, thiếu thì coi là False.
    return TranslateCapabilities(
        languages=frozenset(getattr(caps, "languages", frozenset())),
        uses_context=bool(getattr(caps, "uses_context", False)),
        respects_max_chars=bool(getattr(caps, "respects_max_chars", False)),
        uses_address=bool(getattr(caps, "uses_address", False)),
    )


def uses_context(translator: Any) -> bool:
    return capabilities_of(translator).uses_context


def uses_address(translator: Any) -> bool:
    return capabilities_of(translator).uses_address


def respects_max_chars(translator: Any) -> bool:
    return capabilities_of(translator).respects_max_chars


def is_suggester(translator: Any) -> bool:
    """isinstance(adapter, AddressSuggester): qwen25_hf, qwen25_gguf, mock là True; nllb200 là False."""
    return isinstance(translator, AddressSuggester)


def glossary_pairs(glossary: Sequence[Mapping[str, Any]] | Sequence[tuple[str, str]] | None
                   ) -> list[tuple[str, str]]:
    """options.translation.glossary [{"src": "老张", "vi": "Lão Trương"}] -> [("老张", "Lão Trương")]
    như code khung (bỏ mục thiếu src)."""
    out: list[tuple[str, str]] = []
    for g in glossary or []:
        if isinstance(g, Mapping):
            src, vi = str(g.get("src") or "").strip(), str(g.get("vi") or "").strip()
        else:
            src, vi = str(g[0]).strip(), str(g[1]).strip()
        if src:
            out.append((src, vi))
    return out


def matrix_is_approved(matrix: Mapping[str, Any] | None) -> bool:
    """Ma trận đã duyệt khi approved_version bằng version (và không còn đang gợi ý)."""
    if not isinstance(matrix, Mapping):
        return False
    if matrix.get("status") == "suggesting":
        return False
    version, approved = matrix.get("version"), matrix.get("approved_version")
    return isinstance(version, int) and isinstance(approved, int) and approved == version


def matrix_cell_terms(matrix: Mapping[str, Any] | None) -> dict[tuple[str, str], str | None]:
    """(from, to) -> term của ma trận (term null khi ô "—")."""
    out: dict[tuple[str, str], str | None] = {}
    for c in (matrix or {}).get("cells") or []:
        if isinstance(c, Mapping) and c.get("from") and c.get("to"):
            term = c.get("term")
            value = str(term).strip() if isinstance(term, str) else ""
            out[(str(c["from"]), str(c["to"]))] = value or None
    return out


def self_term_of(matrix: Mapping[str, Any] | None, speaker: str) -> str:
    value = ((matrix or {}).get("self_terms") or {}).get(speaker)
    return str(value).strip() if isinstance(value, str) and value.strip() else DEFAULT_SELF_TERM


def build_address_ctx(job: Mapping[str, Any]) -> dict[int, AddressCtx]:
    """Ngữ cảnh xưng hô của từng câu đã có người nói và người nghe, theo ma trận của job.json.

    Như hàm của mục Giao diện nội bộ; khoá là "id" số của câu (seg_00012 <-> 12), nhân vật là nhãn SPK_n."""
    m = job.get("address_matrix") or {}
    cell = matrix_cell_terms(m)
    out: dict[int, AddressCtx] = {}
    for seg in job.get("segments") or []:
        speaker, addressee = seg.get("speaker"), seg.get("addressee")
        if not speaker or not addressee:
            continue
        out[int(seg["id"])] = AddressCtx(speaker=str(speaker), addressee=str(addressee),
                                         term=cell.get((str(speaker), str(addressee))),
                                         self_term=self_term_of(m, str(speaker)))
    return out


def lookup_ctx(address: Mapping[Any, AddressCtx] | None, seg_id: int) -> AddressCtx | None:
    """Tra ngữ cảnh theo id số (12) hoặc id API (seg_00012)."""
    if not address:
        return None
    ctx = address.get(seg_id)
    if ctx is None:
        ctx = address.get(f"seg_{seg_id:05d}")
    return ctx


def speaker_names(job: Mapping[str, Any]) -> dict[str, str]:
    """"SPK_0" -> tên đã đặt (thiếu tên thì dùng nhãn)."""
    out: dict[str, str] = {}
    for label, sp in (job.get("speakers") or {}).items():
        name = (sp or {}).get("name") if isinstance(sp, Mapping) else None
        out[str(label)] = str(name).strip() if isinstance(name, str) and name.strip() else str(label)
    return out


def speaker_infos(job: Mapping[str, Any]) -> dict[str, SpeakerInfo]:
    names = speaker_names(job)
    out: dict[str, SpeakerInfo] = {}
    for label, sp in (job.get("speakers") or {}).items():
        sp = sp if isinstance(sp, Mapping) else {}
        relation = sp.get("relation")
        out[str(label)] = SpeakerInfo(name=names[str(label)], gender=sp.get("gender"),
                                      relation=dict(relation) if isinstance(relation, Mapping) else None)
    return out


def make_item(seg: Mapping[str, Any], max_chars: int, ctx: AddressCtx | None, with_address: bool,
              text: str | None = None, *,
              syllables: tuple[int, ...] | None = None) -> TranslateItem:
    """TranslateItem của code khung cho một câu; with_address=False (nllb200) thì bỏ trường xưng hô.
    syllables là (vi_min_syllables, vi_max_syllables) khi dịch theo ngân sách âm tiết (docs/adr/0993), có thể
    kèm số âm tiết mục tiêu ở vị trí thứ ba (docs/adr/1008)."""
    item = TranslateItem(id=int(seg["id"]), text=str(seg.get("text") if text is None else text),
                         max_chars=int(max_chars), speaker=seg.get("speaker"))
    if syllables is not None:
        item.min_syllables, item.max_syllables = int(syllables[0]), int(syllables[1])
        if len(syllables) > 2:
            item.target_syllables = int(syllables[2])  # type: ignore[misc]
    if with_address and ctx is not None:
        item.addressee = ctx["addressee"]
        item.address_term = ctx["term"]
        item.self_term = ctx["self_term"]
    elif with_address:
        item.addressee = seg.get("addressee")
    return item


def context_line(seg: Mapping[str, Any], vi: str | None = None) -> ContextLine:
    value = seg.get("vi") if vi is None else vi
    return ContextLine(id=int(seg["id"]), speaker=seg.get("speaker"), text=str(seg.get("text") or ""),
                       vi=str(value) if isinstance(value, str) and value.strip() else None)


__all__ = [
    "ADDRESSEE_ALL", "DEFAULT_GROUP_TERM", "DEFAULT_SELF_TERM", "LANG_NAMES", "SOURCE_LANGS", "AddressCtx",
    "AddressSuggester", "AddressSuggestion", "ContextLine", "ContextTranslator", "GenerativeTranslator",
    "SpeakerInfo", "StoryReader", "TranslateCapabilities", "TranslateContext", "TranslateItem",
    "TranslationReviewer", "Translator", "build_address_ctx", "capabilities_of", "context_line",
    "glossary_pairs", "is_reviewer", "is_story_reader", "is_suggester", "lookup_ctx", "make_item",
    "matrix_cell_terms", "matrix_is_approved", "respects_max_chars", "self_term_of", "speaker_infos",
    "speaker_names", "uses_address", "uses_context",
]
