"""Khâu dịch sang tiếng Việt theo ma trận xưng hô đã duyệt.

Điểm vào mà dubcore.run gọi (dubcore.core.stage_api): run(job_dir, cfg, progress) cho khâu translate và
run_task(task, job_dir, cfg, segment_ids, progress) cho tác vụ lẻ retranslate, shorten, address_suggest.

Hàm chung theo mục "Giao diện nội bộ" (docs/dev/conventions.md mục 2): Translator, AddressCtx,
build_address_ctx, suggest_address, check_address, translate_segments, translate_one, shorten_one,
vi_max_chars, count_syllables, compute_syllable_budget. Module con: api (giao diện, ngữ cảnh), address
(xưng hô), core (hàm dịch), budget (ngân sách âm tiết, docs/adr/0993), prompts (prompt và cách đọc câu trả lời
của LLM), llm (ChatTranslator cho adapter qwen, llm_api), story (đọc hiểu kịch bản và vai vế, docs/adr/1011),
review (LLM soát lại bản dịch, docs/adr/1012), stage (khâu và tác vụ lẻ).

Tên được nạp lười (PEP 562) để ``import dubcore.translate`` không kéo theo registry hay jobfile.
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

_EXPORTS: dict[str, str] = {
    "run": "dubcore.translate.stage",
    "run_task": "dubcore.translate.stage",
    "Translator": "dubcore.translate.api",
    "AddressSuggester": "dubcore.translate.api",
    "AddressCtx": "dubcore.translate.api",
    "TranslateContext": "dubcore.translate.api",
    "TranslateItem": "dubcore.translate.api",
    "ContextLine": "dubcore.translate.api",
    "build_address_ctx": "dubcore.translate.api",
    "suggest_address": "dubcore.translate.address",
    "check_address": "dubcore.translate.address",
    "other_terms_for": "dubcore.translate.address",
    "default_term": "dubcore.translate.address",
    "build_matrix": "dubcore.translate.address",
    "translate_segments": "dubcore.translate.core",
    "translate_one": "dubcore.translate.core",
    "shorten_one": "dubcore.translate.core",
    "vi_max_chars": "dubcore.translate.core",
    "count_syllables": "dubcore.translate.budget",
    "compute_syllable_budget": "dubcore.translate.budget",
    "ChatTranslator": "dubcore.translate.llm",
    "chat_capabilities": "dubcore.translate.llm",
}

if TYPE_CHECKING:
    from dubcore.translate.address import (
        build_matrix,
        check_address,
        default_term,
        other_terms_for,
        suggest_address,
    )
    from dubcore.translate.api import (
        AddressCtx,
        AddressSuggester,
        ContextLine,
        TranslateContext,
        TranslateItem,
        Translator,
        build_address_ctx,
    )
    from dubcore.translate.budget import compute_syllable_budget, count_syllables
    from dubcore.translate.core import shorten_one, translate_one, translate_segments, vi_max_chars
    from dubcore.translate.llm import ChatTranslator, chat_capabilities
    from dubcore.translate.stage import run, run_task


def __getattr__(name: str) -> Any:
    module = _EXPORTS.get(name)
    if module is None:
        raise AttributeError(f"module 'dubcore.translate' has no attribute {name!r}")
    value = getattr(importlib.import_module(module), name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted([*globals(), *_EXPORTS])


__all__ = [
    "AddressCtx",
    "AddressSuggester",
    "ChatTranslator",
    "ContextLine",
    "TranslateContext",
    "TranslateItem",
    "Translator",
    "build_address_ctx",
    "build_matrix",
    "chat_capabilities",
    "check_address",
    "compute_syllable_budget",
    "count_syllables",
    "default_term",
    "other_terms_for",
    "run",
    "run_task",
    "shorten_one",
    "suggest_address",
    "translate_one",
    "translate_segments",
    "vi_max_chars",
]
