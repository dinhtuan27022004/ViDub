"""Tuỳ chọn job (options): mặc định từ configs/pipeline.yaml, gộp sâu, kiểm adapter theo capabilities.

Dùng chung cho POST /jobs, POST /jobs/import và rerun (Hợp đồng API, Schema Job; Adapter và so sánh TTS):

- `default_options()`: options đầy đủ mặc định; tts.adapter và translation.adapter là adapter của khối
  stages gốc trong cấu hình (dubcore.core.config.default_job_options), nên options lưu tên cụ thể và đổi cấu
  hình sau này không ảnh hưởng job cũ.
- `parse_options_json(raw)`: chuỗi JSON của trường options trong form: không phải JSON (hay không phải
  object) là 400 VALIDATION_ERROR; sai schema JobOptionsInput (kể cả source_lang "ja") là 422
  INVALID_OPTIONS với details.field (ADR 0621).
- `merge_options(base, update)`: gộp sâu phần client gửi (exclude_unset) vào options cũ.
- `validate_adapters(options, explicit=...)`: 422 INVALID_OPTIONS khi adapter client gửi không có trong
  capabilities hoặc available=false, hay duration_mode ngoài duration_modes của adapter TTS đã chọn
  (docs/adr/0820).

Capabilities lấy từ khoá Redis worker:gpu:capabilities (worker GPU ghi khi khởi động); worker chưa từng chạy
hoặc Redis lỗi thì dựng bằng dubcore.core.registry.describe_stage trong venv core (available theo venv đã
dựng hay chưa), có cache 60 giây.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import ValidationError

from app.core.heartbeat import read_gpu_capabilities
from app.errors import ApiError, validation_error
from app.schemas.jobs import JobOptions, JobOptionsInput
from app.settings import get_settings

logger = logging.getLogger(__name__)

CapabilityStage = Literal["tts", "translate"]
_CACHE_TTL_SEC = 60.0
_lock = threading.Lock()
_config_cache: dict[tuple[str, tuple[tuple[str, int, int], ...]], dict[str, Any]] = {}
_describe_cache: dict[tuple[str, str, str], tuple[float, list[dict[str, Any]]]] = {}


@dataclass(frozen=True, slots=True)
class AdapterCapability:
    """Một mục capabilities.adapters.<tts|translate> (đủ trường API cần để kiểm options)."""

    name: str
    available: bool
    clone: bool | None = None
    needs_ref_text: bool | None = None
    duration_modes: tuple[int, ...] = ()


# ---- Cấu hình pipeline ----
def pipeline_config() -> dict[str, Any]:
    """configs/pipeline.yaml (DUB_CONFIG) đã gộp includes và mở rộng biến môi trường; đọc lại khi file đó hoặc
    file include đổi."""
    from dubcore.core.config import config_fingerprint, load_config

    path = Path(get_settings().DUB_CONFIG)
    key = (str(path), config_fingerprint(path))
    with _lock:
        cached = _config_cache.get(key)
    if cached is not None:
        return cached
    cfg = load_config(path)
    with _lock:
        _config_cache.clear()
        _config_cache[key] = cfg
    return cfg


def default_options() -> dict[str, Any]:
    """options mặc định đủ trường (adapter TTS và dịch theo khối stages gốc của configs/pipeline.yaml)."""
    from dubcore.core.config import default_job_options

    defaults = default_job_options(pipeline_config())
    # Ép kiểu theo JobOptions để số thực, số nguyên đúng như response mẫu (17.0, -12.0).
    return JobOptions.model_validate(defaults).model_dump(mode="json")


def deep_merge(base: Mapping[str, Any], update: Mapping[str, Any]) -> dict[str, Any]:
    """Gộp sâu: object gộp theo khoá, giá trị khác (kể cả danh sách và null) thay thế."""
    out: dict[str, Any] = dict(base)
    for key, value in update.items():
        current = out.get(key)
        if isinstance(value, Mapping) and isinstance(current, Mapping):
            out[key] = deep_merge(current, value)
        else:
            out[key] = value
    return out


def input_dump(options: JobOptionsInput) -> dict[str, Any]:
    """Phần client thật sự gửi (phân biệt “không gửi” với null)."""
    return options.model_dump(mode="json", exclude_unset=True)


def merge_options(base: Mapping[str, Any], update: JobOptionsInput | Mapping[str, Any]) -> dict[str, Any]:
    """Gộp options client gửi vào base rồi kiểm lại bằng JobOptions; sai thì 422 INVALID_OPTIONS."""
    patch = input_dump(update) if isinstance(update, JobOptionsInput) else dict(update)
    merged = deep_merge(base, patch)
    return checked_options(merged)


def checked_options(options: Mapping[str, Any]) -> dict[str, Any]:
    """Kiểm options đầy đủ (JobOptions) và luật min_speakers <= max_speakers; trả bản đã chuẩn hoá."""
    try:
        model = JobOptions.model_validate(options)
    except ValidationError as exc:
        raise invalid_options(_first_field(exc), _first_issue(exc)) from None
    diarize = model.diarize
    if (
        diarize.min_speakers is not None
        and diarize.max_speakers is not None
        and diarize.min_speakers > diarize.max_speakers
    ):
        raise invalid_options("diarize.min_speakers", "min_speakers không được lớn hơn max_speakers")
    return model.model_dump(mode="json")


def invalid_options(field: str, issue: str | None = None) -> ApiError:
    """422 INVALID_OPTIONS với details.field (và details.issue khi có)."""
    details: dict[str, Any] = {"field": field}
    if issue:
        details["issue"] = issue
    return ApiError("INVALID_OPTIONS", details=details)


def _loc_field(loc: Sequence[Any]) -> str:
    parts = [str(part) for part in loc if not isinstance(part, int)]
    return ".".join(parts) or "options"


def _first_field(exc: ValidationError) -> str:
    errors = exc.errors()
    return _loc_field(errors[0]["loc"]) if errors else "options"


def _first_issue(exc: ValidationError) -> str | None:
    errors = exc.errors()
    return str(errors[0].get("msg")) if errors else None


def parse_options_value(value: Any) -> JobOptionsInput:
    """Object options (đã đọc JSON) -> JobOptionsInput; sai schema là 422 INVALID_OPTIONS."""
    if value is None:
        return JobOptionsInput()
    if not isinstance(value, Mapping):
        raise validation_error([("options", "phải là một object JSON")])
    try:
        return JobOptionsInput.model_validate(value)
    except ValidationError as exc:
        raise invalid_options(_first_field(exc), _first_issue(exc)) from None


def parse_options_json(raw: str | bytes | None) -> JobOptionsInput:
    """Trường options của form multipart: rỗng thì {}; không phải JSON hoặc không phải object là 400."""
    import json

    if raw is None:
        return JobOptionsInput()
    text = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else raw
    if not text.strip():
        return JobOptionsInput()
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        raise validation_error([("options", "không phải JSON hợp lệ")]) from None
    return parse_options_value(value)


# ---- Capabilities ----
def _describe(stage: CapabilityStage) -> list[dict[str, Any]]:
    from dubcore.core.registry import describe_stage

    settings = get_settings()
    key = (str(settings.DUB_CONFIG), settings.DUB_PROFILE, stage)
    now = time.monotonic()
    with _lock:
        cached = _describe_cache.get(key)
    if cached is not None and now - cached[0] < _CACHE_TTL_SEC:
        return cached[1]
    items = describe_stage(pipeline_config(), stage, settings.DUB_PROFILE)
    with _lock:
        _describe_cache[key] = (now, items)
    return items


def _to_capability(item: Mapping[str, Any]) -> AdapterCapability | None:
    name = item.get("name")
    if not isinstance(name, str) or not name:
        return None
    modes_raw = item.get("duration_modes") or ()
    modes = tuple(int(mode) for mode in modes_raw if isinstance(mode, int) and not isinstance(mode, bool))
    clone = item.get("clone")
    needs_ref_text = item.get("needs_ref_text")
    return AdapterCapability(
        name=name,
        available=bool(item.get("available", False)),
        clone=bool(clone) if isinstance(clone, bool) else None,
        needs_ref_text=bool(needs_ref_text) if isinstance(needs_ref_text, bool) else None,
        duration_modes=modes,
    )


def adapter_capabilities(stage: CapabilityStage) -> dict[str, AdapterCapability]:
    """Adapter của khâu theo tên: từ worker:gpu:capabilities, không có thì từ registry trong venv core."""
    items: list[Any] | None = None
    try:
        published = read_gpu_capabilities()
    except Exception:
        logger.warning("Không đọc được worker:gpu:capabilities, dùng registry cục bộ", exc_info=True)
        published = None
    if published is not None and isinstance(published.get(stage), list):
        items = published[stage]
    if items is None:
        try:
            items = _describe(stage)
        except Exception:
            logger.exception("Không dựng được capabilities của khâu %s", stage)
            items = []
    out: dict[str, AdapterCapability] = {}
    for item in items:
        if isinstance(item, Mapping):
            cap = _to_capability(item)
            if cap is not None:
                out[cap.name] = cap
    return out


def tts_capability(name: str) -> AdapterCapability | None:
    return adapter_capabilities("tts").get(name)


def check_adapter_available(stage: CapabilityStage, name: str, field: str) -> AdapterCapability:
    """422 INVALID_OPTIONS (details.field) khi adapter không có trong capabilities hoặc available=false."""
    cap = adapter_capabilities(stage).get(name)
    if cap is None:
        raise invalid_options(field, f"không có adapter {name}")
    if not cap.available:
        raise invalid_options(field, f"adapter {name} chưa sẵn sàng")
    return cap


def validate_adapters(
    options: Mapping[str, Any],
    *,
    explicit: Mapping[str, Any],
) -> None:
    """Kiểm adapter và duration_mode của options đầy đủ.

    explicit là phần client gửi (input_dump): chỉ adapter client gửi mới phải có trong capabilities và
    available=true (adapter mặc định từ cấu hình luôn được nhận, kể cả khi worker GPU chưa chạy).
    duration_mode luôn phải thuộc duration_modes của adapter TTS đã chọn khi capabilities biết adapter đó.
    """
    tts_opts = options.get("tts") or {}
    translation_opts = options.get("translation") or {}
    sent_tts = explicit.get("tts") or {}
    sent_translation = explicit.get("translation") or {}
    tts_name = str(tts_opts.get("adapter"))
    tts_cap: AdapterCapability | None
    if "adapter" in sent_tts:
        tts_cap = check_adapter_available("tts", tts_name, "tts.adapter")
    else:
        tts_cap = tts_capability(tts_name)
    if "adapter" in sent_translation:
        check_adapter_available("translate", str(translation_opts.get("adapter")), "translation.adapter")
    mode = tts_opts.get("duration_mode")
    if tts_cap is not None and tts_cap.duration_modes and mode not in tts_cap.duration_modes:
        raise invalid_options(
            "tts.duration_mode",
            f"{tts_name} chỉ hỗ trợ mức {', '.join(str(m) for m in tts_cap.duration_modes)}",
        )


def adapter_clones(name: str) -> bool:
    """Adapter TTS có clone giọng không (clone=false như mms_tts_vie thì bỏ qua kiểm giọng nhân vật).
    Không biết adapter thì coi như có clone (kiểm chặt hơn)."""
    cap = tts_capability(name)
    return True if cap is None or cap.clone is None else cap.clone


def clear_caches() -> None:
    """Xoá cache cấu hình và capabilities (test)."""
    with _lock:
        _config_cache.clear()
        _describe_cache.clear()


__all__ = [
    "AdapterCapability",
    "adapter_capabilities",
    "adapter_clones",
    "check_adapter_available",
    "checked_options",
    "clear_caches",
    "deep_merge",
    "default_options",
    "input_dump",
    "invalid_options",
    "merge_options",
    "parse_options_json",
    "parse_options_value",
    "pipeline_config",
    "tts_capability",
    "validate_adapters",
]
