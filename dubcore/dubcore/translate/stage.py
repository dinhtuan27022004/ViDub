"""Khâu translate và tác vụ lẻ retranslate, shorten, address_suggest (điểm vào của dubcore.run).

run(job_dir, cfg, progress): máy tự lo ma trận xưng hô trước khi dịch (lồng tiếng trước, sửa sau;
docs/adr/1010): chưa có ma trận (job mới, vừa nhận lại nhân vật) hoặc còn đang gợi ý dở thì gợi ý như tác vụ
address_suggest; ma trận ready mà chưa duyệt bản hiện tại (người dùng sửa sau khi đã có video) thì duyệt
nguyên bản đó. Dịch theo lô (8 câu, 4 khi --degrade 1; đọc stages.translate.batch_size/degraded_batch_size
nếu cấu hình có) kèm 3 câu ngữ cảnh trước và sau, ghi job.json sau mỗi lô nên chạy lại sau OOM hay
WORKER_LOST bỏ qua câu đã dịch.

Đọc hiểu kịch bản (docs/adr/1011): trước khi gợi ý ma trận (và trước khi dịch nếu story chưa có hay đã cũ),
adapter có LLM đọc cả kịch bản, ghi khối story vào job.json; story được dùng lại khi chạy lại khâu nếu nhãn
nhân vật và các câu gốc không đổi (fingerprint). Soát lại bản dịch (docs/adr/1012): sau khi kiểm độ dài, LLM
soát từng cửa sổ câu, bản sửa qua kiểm tra mới được nhận (dubcore.translate.review).

Tiến độ của khâu:
- gợi ý xưng hô khi chưa có ma trận (gồm đọc hiểu kịch bản): 0 đến 0,15;
- hoặc chỉ đọc hiểu kịch bản khi ma trận đã có mà story chưa có: 0 đến 0,04;
- dịch: tới 0,8, áp xưng hô 0,8 đến 0,9, kiểm độ dài 0,9 đến 1 khi không soát;
- khi soát: dịch tới 0,65, áp xưng hô 0,65 đến 0,7, kiểm độ dài 0,7 đến 0,75, "Soát lại bản dịch" 0,75 đến 1.

run_task(task, job_dir, cfg, segment_ids, progress): retranslate và shorten báo segment_done/segment_failed
từng câu (dubcore.core.stage_api.run_segments) và ghi job.json ngay sau mỗi câu; address_suggest chạy cho cả
job (đọc hiểu kịch bản trước nếu cần), ghi story, segments[].addressee, speakers[].relation và address_matrix.

Câu không lời (docs/adr/0997): trước khi dịch, câu cần dịch mà luật dubcore.translate.nonverbal nhận
ra (tiếng hét, tiếng cười, cảm thán, mô tả âm thanh trong ngoặc) được giữ tiếng gốc ngay, không gọi LLM:
keep_original=true, keep_original_by="rule", vi=null, translation.reason="nonverbal", cờ độ dài và xưng
hô false. LLM trả "<GIỮ>" thì keep_original_by="llm". Câu người dùng đã quyết (keep_original_by="user")
không bị luật hay LLM đổi. Câu keep_original không dịch, không hậu kiểm xưng hô và độ dài; khâu tts bỏ
qua, khâu mix phát lại giọng gốc (stems/vocals.wav) ở khoảng đó. retranslate luôn dịch (câu đang giữ
tiếng gốc thành câu dịch, keep_original_by="user").
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from dubcore.core import jobfile, registry
from dubcore.core.crosstalk import annotate_rooms
from dubcore.core.errors import ADDRESS_MATRIX_NOT_APPROVED
from dubcore.core.interfaces import AdapterError, ProgressFn, Stage, StageError, TaskProgress, is_oom
from dubcore.core.progress import emit_metrics, scaled
from dubcore.core.stage_api import TaskOutcome, run_segments
from dubcore.translate.address import build_matrix, check_address, other_terms_for, suggest_address
from dubcore.translate.api import (
    SOURCE_LANGS,
    AddressCtx,
    TranslateContext,
    build_address_ctx,
    capabilities_of,
    glossary_pairs,
    is_reviewer,
    is_story_reader,
    is_suggester,
    make_item,
    matrix_is_approved,
    speaker_infos,
    speaker_names,
    uses_context,
)
from dubcore.translate.budget import (
    DEFAULT_SEC_PER_SYLLABLE,
    compute_syllable_budget,
    compute_syllable_plan,
    count_syllables,
    length_flags,
    min_fill_of,
    resolve_sec_per_syllable,
)
from dubcore.translate.core import (
    DEFAULT_BATCH_SIZE,
    DEFAULT_CONTEXT,
    DEFAULT_MAX_CPS,
    RETRANSLATE_CONTEXT,
    fit_lengths,
    neighbors_context,
    one_item,
    shorten_one,
    translate_one,
    translate_segments,
    vi_max_chars,
)
from dubcore.translate.nonverbal import BY_RULE, BY_USER, REASON_NONVERBAL, is_nonverbal, vi_keep_allowed
from dubcore.translate.phrasing import assign_vi_phrases
from dubcore.translate.readdress import readdress
from dubcore.translate.review import MSG_REVIEW, count_reviewable, review_job, review_settings
from dubcore.translate.story import (
    clean_story,
    display_names,
    story_labels,
    story_record,
    usable_story,
)

log = logging.getLogger(__name__)

DEGRADED_BATCH_SIZE = 4          # --degrade 1 (bảng "Chạy model trên GPU": lô 4 câu)
DEFAULT_WINDOW = 8               # address_suggest: cửa sổ 8 câu
TASKS = ("retranslate", "shorten", "address_suggest")
MSG_SUGGEST = "Chọn cách các nhân vật xưng hô"
MSG_STORY = "Đọc hiểu kịch bản"
MSG_TRANSLATE = "Dịch lời thoại sang tiếng Việt"
MSG_ADDRESS = "Áp cách xưng hô vào từng câu"
MSG_LENGTH = "Kiểm tra độ dài câu"
# Chặng tiến độ của khâu (docs/adr/1011, 1012).
SUGGEST_END = 0.15               # gợi ý xưng hô khi chưa có ma trận, gồm đọc hiểu kịch bản
STORY_END = 0.04                 # chỉ đọc hiểu kịch bản (ma trận đã có, story chưa có hay đã cũ)
SUGGEST_STORY_SHARE = 0.3        # phần của đọc hiểu kịch bản trong chặng gợi ý xưng hô (và address_suggest)
TRANSLATE_END = 0.8              # cuối chặng dịch khi không soát (áp xưng hô 0,8–0,9, kiểm độ dài 0,9–1)
TRANSLATE_END_REVIEW = 0.65      # cuối chặng dịch khi có soát (áp xưng hô 0,65–0,7, kiểm độ dài 0,7–0,75)
REVIEW_SPAN = 0.25               # soát lại bản dịch: 0,75–1


# ---- cấu hình ----

def translate_options(cfg: Mapping[str, Any]) -> tuple[float, list[Any]]:
    """(max_chars_per_second, glossary) từ cfg["options"]["translation"]."""
    opts = ((cfg.get("options") or {}).get("translation") or {})
    max_cps = opts.get("max_chars_per_second")
    max_cps = float(max_cps) if isinstance(max_cps, (int, float)) and max_cps > 0 else DEFAULT_MAX_CPS
    return max_cps, list(opts.get("glossary") or [])


def length_settings(cfg: Mapping[str, Any]) -> tuple[float, float]:
    """(sec_per_syllable, min_fill) của ngân sách âm tiết (docs/adr/0993). sec_per_syllable là của adapter TTS
    mà job sẽ dùng: dubcore.run ghi sẵn ở cfg["tts_sec_per_syllable"]; cfg tự dựng (test) không có thì đọc
    stages.tts nếu có, rồi giải từ file cấu hình theo profile và options.tts.adapter, cuối cùng là 0,24."""
    sps = cfg.get("tts_sec_per_syllable")
    if not (isinstance(sps, (int, float)) and not isinstance(sps, bool) and sps > 0):
        tts = (cfg.get("stages") or {}).get("tts")
        duration = (tts.get("duration") or {}) if isinstance(tts, Mapping) else {}
        sps = duration.get("sec_per_syllable")
    if not (isinstance(sps, (int, float)) and not isinstance(sps, bool) and sps > 0):
        sps = DEFAULT_SEC_PER_SYLLABLE
        path, profile = cfg.get("config_path"), cfg.get("profile")
        if path and profile:
            try:
                full = registry.load_config(path)
                sps = resolve_sec_per_syllable(full, str(profile), cfg.get("options") or {})
            except Exception as e:  # cấu hình hỏng không làm hỏng khâu dịch
                log.warning("không đọc được sec_per_syllable của tts từ %s: %s", path, e)
    return float(sps), min_fill_of(cfg.get("options"))


def batch_settings(cfg: Mapping[str, Any]) -> tuple[int, int]:
    """(cỡ lô, số câu ngữ cảnh). Lô 8 câu, 4 câu khi --degrade 1; ngữ cảnh 3 câu (context_lines của khối
    stages.translate hoặc params của adapter)."""
    st = (cfg.get("stages") or {}).get("translate") or {}
    params = st.get("params") or {}
    batch = int(st.get("batch_size") or DEFAULT_BATCH_SIZE)
    if int(cfg.get("degrade") or cfg.get("oom_level") or 0) > 0:
        batch = min(batch, int(st.get("degraded_batch_size") or DEGRADED_BATCH_SIZE))
    context = st.get("context_lines", params.get("context_lines", DEFAULT_CONTEXT))
    return max(1, batch), max(0, int(context if context is not None else DEFAULT_CONTEXT))


def resolve_source_lang(job: Mapping[str, Any], cfg: Mapping[str, Any]) -> str:
    """Ngôn ngữ nguồn để dịch: source_lang khâu asr đã ghi (en/zh), hoặc detected_lang, hoặc tuỳ chọn job."""
    for cand in (job.get("source_lang"), job.get("detected_lang"),
                 (cfg.get("options") or {}).get("source_lang")):
        if cand in SOURCE_LANGS:
            return str(cand)
    raise StageError("LANGUAGE_NOT_SUPPORTED",
                     "Chưa xác định được ngôn ngữ của video (chỉ dịch tiếng Anh hoặc tiếng Trung)",
                     {"detected_lang": job.get("detected_lang"),
                      "detected_lang_prob": job.get("detected_lang_prob")})


def _check_language(adapter: Any, source_lang: str) -> None:
    langs = capabilities_of(adapter).languages
    if langs and source_lang not in langs:
        raise AdapterError("LANGUAGE_NOT_SUPPORTED", f"adapter {getattr(adapter, 'name', '?')} không dịch "
                           f"{source_lang}", source_lang=source_lang)


def story_enabled(cfg: Mapping[str, Any]) -> bool:
    """stages.translate.story.enabled (mặc định bật; ``story: false`` là tắt)."""
    raw = ((cfg.get("stages") or {}).get("translate") or {}).get("story")
    if raw is False:
        return False
    return not isinstance(raw, Mapping) or bool(raw.get("enabled", True))


def _create(stage_cfg: Mapping[str, Any]) -> Any:
    return registry.create_from_config(Stage.TRANSLATE, stage_cfg)


def _load(adapter: Any) -> None:
    t0 = time.monotonic()
    adapter.load()
    emit_metrics(load_s=round(time.monotonic() - t0, 2), adapter=getattr(adapter, "name", None))


def _ordered(job: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Các câu theo thời gian, câu ở chỗ hai người nói chồng có thêm talk_room_s (ADR 1039)."""
    annotate_rooms(job)
    return sorted((s for s in job.get("segments") or [] if isinstance(s, dict)),
                  key=lambda s: (float(s.get("start") or 0.0), int(s["id"])))


def _ensure_matrix(job_dir: Path, cfg: Mapping[str, Any], job: dict[str, Any],
                   progress: ProgressFn) -> tuple[dict[str, Any], Mapping[str, Any]]:
    """Ma trận xưng hô đã duyệt cho lần dịch này (docs/adr/1010); trả (job, ma trận) đọc lại sau khi ghi.

    - Đã duyệt bản hiện tại: dùng luôn, không ghi gì.
    - Chưa có, hoặc còn status suggesting (gợi ý dở): máy gợi ý như tác vụ address_suggest (LLM, lỗi thì luật
      lùi), rồi duyệt.
    - ready mà chưa duyệt bản hiện tại (người dùng sửa ô rồi chạy lại từ translate): duyệt nguyên bản đó, giữ
      ô đã sửa.
    Duyệt = approved_version bằng version, approved_at là lúc duyệt."""
    matrix = job.get("address_matrix")
    if matrix_is_approved(matrix):
        assert isinstance(matrix, Mapping)
        return job, matrix
    if not (isinstance(matrix, Mapping) and matrix.get("status") == "ready"):
        progress(0.0, MSG_SUGGEST)
        _address_suggest(job_dir, cfg, scaled(progress, 0.0, SUGGEST_END))
    with jobfile.edit(job_dir) as current:
        m = current.get("address_matrix")
        if not isinstance(m, dict):
            raise StageError(ADDRESS_MATRIX_NOT_APPROVED, "Không dựng được ma trận xưng hô", {})
        m["status"] = "ready"
        m["approved_version"] = int(m["version"])
        m["approved_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    job = jobfile.load(job_dir)
    log.info("translate: máy tự duyệt ma trận xưng hô v%s", job["address_matrix"]["version"])
    return job, job["address_matrix"]


def _story_items(job: Mapping[str, Any]) -> list[Any]:
    """Mọi câu có lời gốc theo thời gian, dạng TranslateItem cho read_story."""
    return [make_item(s, 0, None, False) for s in _ordered(job) if str(s.get("text") or "").strip()]


def _ensure_story(job_dir: Path, cfg: Mapping[str, Any], reader: Any, source_lang: str,
                  progress: ProgressFn) -> tuple[dict[str, Any] | None, str]:
    """Khối story cho lần chạy này (docs/adr/1011), trả (story, trạng thái):
    - "reused": story trong job.json còn đúng (cùng version và fingerprint), không gọi LLM;
    - "computed": reader (adapter có read_story, đã load) đọc hiểu kịch bản, ghi job.json;
    - "failed": reader lỗi hoặc trả JSON sai hai lần (lỗi OOM thì ném tiếp);
    - "skipped": tắt bằng stages.translate.story.enabled hoặc không có reader.
    Story cũ không còn đúng mà không đọc lại được thì ghi null để prompt và giao diện không dùng thông tin
    sai. Lỗi khác OOM không làm hỏng khâu."""
    job = jobfile.load(job_dir)
    found = usable_story(job)
    if found is not None:
        emit_metrics(story="reused")
        return found, "reused"
    story: dict[str, Any] | None = None
    state = "skipped"
    if story_enabled(cfg) and reader is not None and is_story_reader(reader):
        labels = story_labels(job)
        items = _story_items(job)
        kwargs: dict[str, Any] = {}
        if uses_context(reader):
            kwargs["context"] = TranslateContext(names=speaker_names(job), speakers=speaker_infos(job))
        progress(0.0, MSG_STORY)
        t0 = time.monotonic()
        raw: Any = None
        try:
            raw = reader.read_story(items, labels, source_lang, progress, **kwargs) if items else None
        except Exception as e:
            if is_oom(e):
                raise
            log.error("đọc hiểu kịch bản bằng %s lỗi (%s), tiếp tục không có story",
                      getattr(reader, "name", "?"), e, exc_info=True)
        content = clean_story(raw, labels) if isinstance(raw, Mapping) else None
        chunks = raw.get("chunks") if isinstance(raw, Mapping) else None
        chunks = chunks if isinstance(chunks, int) and not isinstance(chunks, bool) and chunks > 0 else 1
        if content:
            story = story_record(content, job, adapter=getattr(reader, "name", None), source_lang=source_lang,
                                 chunks=chunks)
            state = "computed"
        else:
            state = "failed"
        emit_metrics(story=state, story_s=round(time.monotonic() - t0, 2), story_chunks=chunks,
                     story_characters=len((content or {}).get("characters") or {}),
                     story_relations=len((content or {}).get("relations") or []))
        log.info("đọc hiểu kịch bản: %s (%d phần, %d câu)", state, chunks, len(items))
        progress(1.0, MSG_STORY)
    if story is not None or job.get("story") is not None:
        with jobfile.edit(job_dir) as current:
            current["story"] = story
    return story, state


def _needs_translation(seg: Mapping[str, Any], version: int, keep_manual: bool) -> bool:
    """Câu cần dịch trong lần chạy này: chưa có vi; hoặc vi do máy dịch nhưng translation.stale hay dịch theo
    version ma trận khác. Câu vi_edited=true được giữ khi keep_manual_edits (vẫn hậu kiểm)."""
    if seg.get("keep_original"):
        return False
    vi = seg.get("vi")
    if not isinstance(vi, str) or not vi.strip():
        return bool(str(seg.get("text") or "").strip())
    if seg.get("vi_edited"):
        return not keep_manual
    raw = seg.get("translation")
    tr: Mapping[str, Any] = raw if isinstance(raw, Mapping) else {}
    if tr.get("stale"):
        return True
    mv = tr.get("matrix_version")
    return isinstance(mv, int) and mv != version


def _set_length(seg: dict[str, Any], max_cps: float, sps: float, min_fill: float) -> tuple[bool, bool]:
    """Ghi vi_max_chars, vi_max_syllables, vi_min_syllables của câu; trả (too_long, too_short) theo số âm
    tiết."""
    low, high = compute_syllable_budget(seg, sps, min_fill)
    seg["vi_max_chars"] = vi_max_chars(seg["start"], seg["end"], max_cps)
    seg["vi_max_syllables"], seg["vi_min_syllables"] = high, low
    return length_flags(seg.get("vi"), low, high)


def mark_keep_original(seg: dict[str, Any], by: str, version: int | None) -> None:
    """Câu giữ tiếng gốc: vi null, translation.reason "nonverbal", bỏ cờ độ dài và xưng hô."""
    seg["keep_original"] = True
    seg["keep_original_by"] = by
    seg["vi"] = None
    seg["vi_edited"] = False
    seg["translation"] = {"stale": False, "matrix_version": version, "reason": REASON_NONVERBAL}
    for name in ("address_mismatch", "too_long", "too_short"):
        jobfile.set_flag(seg, name, False)


def _clear_keep(seg: dict[str, Any]) -> None:
    """Câu được dịch: không còn giữ tiếng gốc (giữ keep_original_by="user" nếu người dùng đã quyết)."""
    seg["keep_original"] = False
    if seg.get("keep_original_by") != BY_USER:
        seg.pop("keep_original_by", None)


def detect_nonverbal(segments: list[dict[str, Any]], version: int, keep_manual: bool) -> list[int]:
    """Id các câu cần dịch trong lần chạy này mà luật nhận ra là không lời (người dùng chưa quyết)."""
    return [int(s["id"]) for s in segments
            if _needs_translation(s, version, keep_manual) and s.get("keep_original_by") != BY_USER
            and is_nonverbal(str(s.get("text") or ""))]


# ---- khâu translate ----

def _translation_meta(seg: Mapping[str, Any], version: int) -> dict[str, Any]:
    """translation của câu giữ nguyên lời Việt sau bước áp xưng hô: stale false, matrix_version hiện tại, giữ
    kết quả soát (reviewed, review; docs/adr/1012) vì lời không đổi."""
    prev = seg.get("translation") if isinstance(seg.get("translation"), Mapping) else {}
    assert isinstance(prev, Mapping)
    out: dict[str, Any] = {"stale": False, "matrix_version": version}
    out.update({k: prev[k] for k in ("reviewed", "review") if k in prev})
    return out


def run(job_dir: Path, cfg: dict[str, Any], progress: ProgressFn) -> None:
    """Khâu translate (mục Giao diện nội bộ, dubcore.translate.run): ma trận xưng hô (gợi ý khi cần, gồm đọc
    hiểu kịch bản), đọc hiểu kịch bản khi story chưa có hay đã cũ, dịch theo lô, áp xưng hô, kiểm độ dài, soát
    lại bản dịch (adapter có LLM, stages.translate.review.enabled)."""
    job_dir = Path(job_dir)
    job = jobfile.load(job_dir)
    prior = job.get("address_matrix")
    suggesting = not matrix_is_approved(prior) and \
        not (isinstance(prior, Mapping) and prior.get("status") == "ready")
    job, matrix = _ensure_matrix(job_dir, cfg, job, progress)
    t0 = SUGGEST_END if suggesting else 0.0     # chặng gợi ý xưng hô (gồm đọc hiểu kịch bản) khi có
    version = int(matrix["version"])
    source_lang = resolve_source_lang(job, cfg)
    max_cps, glossary = translate_options(cfg)
    sps, min_fill = length_settings(cfg)
    batch_size, context = batch_settings(cfg)
    review_opts = review_settings(cfg)
    keep_manual = bool((cfg.get("run") or {}).get("keep_manual_edits", True))
    segments = _ordered(job)
    nonverbal = detect_nonverbal(segments, version, keep_manual)
    if nonverbal:
        with jobfile.edit(job_dir) as current:
            by_id = jobfile.segment_map(current)
            for sid in nonverbal:
                mark_keep_original(by_id[sid], BY_RULE, version)
        job = jobfile.load(job_dir)
        segments = _ordered(job)
    keep_ids = {int(s["id"]) for s in segments if not _needs_translation(s, version, keep_manual)}
    other = other_terms_for(matrix)
    total = len(segments) - len(keep_ids)
    adapter = _create(cfg["stages"]["translate"]) \
        if total or (review_opts.enabled and count_reviewable(job)) else None
    will_review = adapter is not None and review_opts.enabled and is_reviewer(adapter)
    t_end = TRANSLATE_END_REVIEW if will_review else TRANSLATE_END   # cuối chặng dịch
    span = (1.0 - REVIEW_SPAN - t_end) / 2 if will_review else (1.0 - t_end) / 2   # áp xưng hô, kiểm độ dài
    log.info("translate: %d câu, dịch %d, giữ %d (%d câu không lời giữ tiếng gốc); lô %d câu, ngữ cảnh "
             "%d; ma trận v%d; nguồn %s; %.2f s/âm tiết, lấp tối thiểu %.0f%%; soát lại %s", len(segments),
             total, len(keep_ids), len(nonverbal), batch_size, context, version, source_lang, sps,
             min_fill * 100, "có" if will_review else "không")

    def persist(batch: list[dict[str, Any]]) -> None:
        with jobfile.edit(job_dir) as current:
            by_id = jobfile.segment_map(current)
            for res in batch:
                seg = by_id.get(int(res["id"]))
                if seg is None:
                    continue
                seg["vi_max_chars"] = res["vi_max_chars"]
                seg["vi_max_syllables"] = res["vi_max_syllables"]
                seg["vi_min_syllables"] = res["vi_min_syllables"]
                if res.get("keep_original"):
                    mark_keep_original(seg, str(res.get("keep_original_by") or BY_RULE), version)
                    continue
                changed = seg.get("vi") != res["vi"]
                seg["vi"] = res["vi"]
                seg["vi_edited"] = False
                _clear_keep(seg)
                seg["translation"] = {"stale": False, "matrix_version": version}   # bản mới: chưa soát
                jobfile.set_flag(seg, "address_mismatch", bool(res.get("address_mismatch")))
                jobfile.set_flag(seg, "too_long", bool(res.get("too_long")))
                jobfile.set_flag(seg, "too_short", bool(res.get("too_short")))
                if changed and seg.get("tts"):
                    seg["tts_stale"] = True

    loaded = False
    try:
        if adapter is not None and (total or will_review):
            _check_language(adapter, source_lang)
            _load(adapter)
            loaded = True
        # Đọc hiểu kịch bản (docs/adr/1011): story còn đúng thì dùng lại; chưa có thì adapter của job đọc (khi
        # ma trận vừa được gợi ý, _address_suggest đã đọc).
        reading = loaded and not suggesting and story_enabled(cfg) and is_story_reader(adapter) \
            and usable_story(job) is None
        if reading:
            story, _ = _ensure_story(job_dir, cfg, adapter, source_lang, scaled(progress, 0.0, STORY_END))
            t0 = STORY_END
        else:
            story, _ = _ensure_story(job_dir, cfg, None, source_lang, progress)
        job = jobfile.load(job_dir)
        address = build_address_ctx(job)
        names, infos = display_names(speaker_names(job), story), speaker_infos(job)
        progress(t0, MSG_TRANSLATE)
        if total:
            assert adapter is not None
            # lỗi chép đồng âm LLM gán người nói đã chỉ ra (job.attribution.corrections, docs/adr/1017): chỉ
            # sửa
            # lời đưa đi dịch, không đổi lời gốc trong job.json
            segments = with_asr_fixes(segments, job.get("attribution"))
            translate_segments(adapter, segments, source_lang, address, glossary, max_cps=max_cps,
                               context=context, batch_size=batch_size, keep_ids=keep_ids,
                               progress=scaled(progress, t0, t_end), names=names, speakers=infos,
                               other_terms=other, on_batch=persist, sec_per_syllable=sps, min_fill=min_fill,
                               story=story)
        progress(t_end, MSG_ADDRESS)

        # Áp xưng hô: hậu kiểm mọi câu đã có lời Việt (câu giữ nguyên chỉ gắn cờ, không dịch lại).
        with jobfile.edit(job_dir) as current:
            segs = _ordered(current)
            address = build_address_ctx(current)
            for k, seg in enumerate(segs):
                vi = seg.get("vi")
                if not seg.get("keep_original") and seg.get("keep_original_by") != BY_USER \
                        and vi_keep_allowed(str(seg.get("text") or ""), vi if isinstance(vi, str) else None):
                    # câu dịch ra toàn thán từ ("Ha ha ha!", "A a a!"): câu không lời, giữ tiếng gốc thay vì
                    # đọc bằng TTS (góp ý 24/11/2026, docs/adr/1017)
                    mark_keep_original(seg, BY_RULE, version)
                    if seg.get("tts"):
                        seg["tts_stale"] = True
                if seg.get("keep_original"):
                    jobfile.set_flag(seg, "address_mismatch", False)
                elif isinstance(vi, str) and vi.strip():
                    ctx = address.get(int(seg["id"]))
                    mismatch = ctx is not None and check_address(str(seg.get("text") or ""), vi, ctx, other,
                                                                 source_lang)
                    jobfile.set_flag(seg, "address_mismatch", mismatch)
                    seg["translation"] = _translation_meta(seg, version)
                if k % 50 == 49:
                    progress(t_end + span * (k + 1) / max(1, len(segs)), MSG_ADDRESS)
            progress(t_end + span, MSG_LENGTH)
            # Kiểm độ dài: ngân sách của mọi câu; too_long/too_short theo số âm tiết (too_long cả khi giọng đã
            # sinh vẫn dài hơn khe).
            for seg in segs:
                too_long, too_short = _set_length(seg, max_cps, sps, min_fill)
                if seg.get("keep_original"):          # giữ tiếng gốc: không có lời Việt để đo
                    jobfile.set_flag(seg, "too_long", False)
                    jobfile.set_flag(seg, "too_short", False)
                elif isinstance(seg.get("vi"), str):
                    tts_long = bool((seg.get("tts") or {}).get("too_long")) and not seg.get("tts_stale")
                    jobfile.set_flag(seg, "too_long", too_long or tts_long)
                    jobfile.set_flag(seg, "too_short", too_short)
        if will_review:
            # Soát lại bản dịch (docs/adr/1012): cửa sổ câu, chỉ nhận bản sửa qua validate_correction.
            start = 1.0 - REVIEW_SPAN
            progress(start, MSG_REVIEW)
            review_job(adapter, job_dir, source_lang, review_opts, scaled(progress, start, 1.0),
                       glossary=glossary, max_cps=max_cps, sec_per_syllable=sps, min_fill=min_fill)
        # Chia câu Việt theo cụm lời gốc để giọng Việt ngừng theo diễn viên (docs/adr/1016); lời của mọi câu
        # đã
        # chốt nên chạy sau cùng, không báo bước tiến độ riêng.
        phrase_job(adapter if loaded else None, job_dir, source_lang)
        progress(1.0, MSG_REVIEW if will_review else MSG_LENGTH)
    finally:
        if loaded:
            assert adapter is not None
            adapter.unload()


def with_asr_fixes(segments: list[dict[str, Any]], attribution: Any) -> list[dict[str, Any]]:
    """Bản sao các câu có lời gốc đã thay chỗ chép nhầm đồng âm (attribution.corrections: segment_id, from,
    to)
    để dịch đúng nghĩa; câu khác giữ nguyên đối tượng."""
    fixes: dict[int, list[tuple[str, str]]] = {}
    if isinstance(attribution, Mapping):
        for c in attribution.get("corrections") or []:
            if isinstance(c, Mapping) and isinstance(c.get("segment_id"), int) and c.get("from") \
                    and c.get("to"):
                fixes.setdefault(int(c["segment_id"]), []).append((str(c["from"]), str(c["to"])))
    if not fixes:
        return segments
    out: list[dict[str, Any]] = []
    for seg in segments:
        pairs = fixes.get(int(seg["id"]))
        text = str(seg.get("text") or "")
        if pairs and any(a in text for a, _b in pairs):
            for a, b in pairs:
                text = text.replace(a, b)
            seg = {**seg, "text": text}
        out.append(seg)
    return out


def phrase_job(adapter: Any | None, job_dir: Path, source_lang: str) -> int:
    """Ghi segments[].vi_phrases cho mọi câu (dubcore.translate.phrasing): câu có từ hai cụm lời gốc nhận danh
    sách đoạn, câu khác bỏ trường này. Gọi LLM ngoài khoá job.json. Trả số câu có vi_phrases."""
    job = jobfile.load(job_dir)
    result = assign_vi_phrases(adapter, _ordered(job), source_lang)
    with jobfile.edit(job_dir) as current:
        for seg in current.get("segments") or []:
            if not isinstance(seg, dict):
                continue
            parts = result.get(int(seg["id"]))
            # câu đổi lời giữa lúc hỏi LLM: bỏ, khâu tts tự chia lại theo tỉ lệ
            if parts and " ".join(parts).split() == str(seg.get("vi") or "").split():
                seg["vi_phrases"] = list(parts)
            else:
                seg.pop("vi_phrases", None)
    return sum(1 for v in result.values() if v)


def _phrases_patch(adapter: Any, seg: Mapping[str, Any], vi: str,
                   source_lang: str | None) -> list[str] | None:
    """vi_phrases cho một câu vừa đổi lời ở tác vụ lẻ (retranslate, shorten)."""
    one = assign_vi_phrases(adapter, [{**seg, "vi": vi, "vi_phrases": None}], source_lang or "en")
    return one.get(int(seg["id"]))


# ---- tác vụ lẻ ----

def _suggester(cfg: Mapping[str, Any], primary: Any) -> Any | None:
    """Adapter cho address_suggest/shorten: adapter của job nếu là AddressSuggester, không thì adapter mặc
    định của máy chủ (stages_default.translate, ví dụ qwen25_hf), không có nữa thì None."""
    if primary is not None and is_suggester(primary):
        return primary
    default = (cfg.get("stages_default") or {}).get("translate")
    if not default or default.get("adapter") == getattr(primary, "name", None):
        return None
    try:
        fallback = _create(default)
    except AdapterError as e:
        log.warning("không tạo được adapter mặc định %s: %s", default.get("adapter"), e)
        return None
    return fallback if is_suggester(fallback) else None


def _neighbors(segments: list[dict[str, Any]], idx: int,
               n: int = RETRANSLATE_CONTEXT) -> list[dict[str, Any]]:
    pos = next(i for i, s in enumerate(segments) if int(s["id"]) == idx)
    return segments[max(0, pos - n):pos] + segments[pos + 1:pos + 1 + n]


def run_task(task: str, job_dir: Path, cfg: dict[str, Any], segment_ids: list[str],
             progress: TaskProgress) -> TaskOutcome | dict[str, Any]:
    """retranslate | shorten (theo --segments) và address_suggest (cả job)."""
    job_dir = Path(job_dir)
    if task == "address_suggest":
        return _address_suggest(job_dir, cfg, progress)
    if task == "retranslate":
        return _retranslate(job_dir, cfg, segment_ids, progress)
    if task == "shorten":
        return _shorten(job_dir, cfg, segment_ids, progress)
    raise StageError("STAGE_FAILED", f"tác vụ {task} không thuộc khâu translate",
                     {"adapter_code": "UNKNOWN_TASK"})


def _retranslate(job_dir: Path, cfg: Mapping[str, Any], segment_ids: list[str],
                 progress: TaskProgress) -> TaskOutcome:
    """Dịch lại từng câu theo ma trận hiện tại (nút "Dịch giúp tôi" và approve ma trận đã sửa): 2 câu trước
    và sau làm ngữ cảnh, lệch xưng hô thì dịch lại một lần với nhắc rõ, dài quá thì rút gọn tối đa 2 lần.
    Ghi vi, vi_edited=false, tts_stale=true, translation.stale=false và flags.address_mismatch. Câu có
    task_params readdress (câu đã sửa tay khi approve ma trận, docs/adr/1033) chỉ đổi xưng hô, xem
    _readdress_one."""
    job = jobfile.load(job_dir)
    source_lang = resolve_source_lang(job, cfg)
    max_cps, glossary = translate_options(cfg)
    sps, min_fill = length_settings(cfg)
    matrix = job.get("address_matrix") if isinstance(job.get("address_matrix"), Mapping) else None
    version = matrix.get("version") if matrix else None
    other = other_terms_for(matrix)
    story = usable_story(job)
    names = display_names(speaker_names(job), story)
    task_params = cfg.get("task_params") or job.get("task_params") or {}
    adapter = _create(cfg["stages"]["translate"])
    _check_language(adapter, source_lang)
    _load(adapter)
    caps = capabilities_of(adapter)
    try:
        def one(sid: str) -> dict[str, Any]:
            current = jobfile.load(job_dir)
            segs = _ordered(current)
            idx = jobfile.seg_idx(sid)
            seg = jobfile.find_segments(current, [sid])[0]
            ctx = build_address_ctx(current).get(idx)
            budget = vi_max_chars(seg["start"], seg["end"], max_cps)
            syl = compute_syllable_plan(seg, sps, min_fill)
            params = task_params.get(sid) or {}
            if params.get("readdress") and str(seg.get("vi") or "").strip():
                return _readdress_one(job_dir, adapter, seg, sid, ctx, other, source_lang, names, version,
                                      syl)
            hint = params.get("hint")
            neighbors = _neighbors(segs, idx)
            vi = translate_one(adapter, seg, neighbors, source_lang, ctx, hint=hint, max_chars=budget,
                               glossary=glossary, names=names, max_cps=max_cps, syllables=syl, story=story)
            src = str(seg.get("text") or "")
            mismatch = ctx is not None and check_address(src, vi, ctx, other, source_lang)
            if mismatch and caps.uses_address and ctx is not None:
                again = translate_one(adapter, seg, neighbors, source_lang, ctx, hint=hint, max_chars=budget,
                                      glossary=glossary, names=names, max_cps=max_cps, strict=True,
                                      syllables=syl, story=story)
                if not check_address(src, again, ctx, other, source_lang):
                    vi, mismatch = again, False
            if caps.respects_max_chars:   # cùng hậu kiểm độ dài như khâu dịch (rút gọn, dịch lại đầy đủ hơn)
                item = one_item(adapter, seg, ctx, budget, syl)
                outs = [vi]
                if fit_lengths(adapter, [item], [seg], outs, source_lang, glossary_pairs(glossary),
                               neighbors_context(seg, neighbors, names=names, hint=hint, story=story),
                               address=[ctx], other_terms=other):
                    vi = outs[0]
                    mismatch = ctx is not None and check_address(src, vi, ctx, other, source_lang)
            too_long, too_short = length_flags(vi, syl[0], syl[1])
            patch: dict[str, Any] = {
                "vi": vi, "vi_max_chars": budget, "vi_max_syllables": syl[1], "vi_min_syllables": syl[0],
                "vi_edited": False, "tts_stale": True, "keep_original": False,
                "translation": {"stale": False, "matrix_version": version},
                "flags": {"address_mismatch": bool(mismatch), "too_long": too_long, "too_short": too_short},
            }
            if seg.get("keep_original") or seg.get("keep_original_by") == BY_USER:
                patch["keep_original_by"] = BY_USER     # người dùng đã yêu cầu dịch câu này
            patch["vi_phrases"] = _phrases_patch(adapter, seg, vi, source_lang)   # docs/adr/1016
            jobfile.update_segments(job_dir, {sid: patch})
            return {"vi": vi, "address_mismatch": bool(mismatch), "too_long": too_long,
                    "too_short": too_short, "syllables": count_syllables(vi)}

        return run_segments("retranslate", segment_ids, one, progress, task_params,
                            message="Đã dịch {done}/{total} câu")
    finally:
        adapter.unload()


def _readdress_one(job_dir: Path, adapter: Any, seg: Mapping[str, Any], sid: str, ctx: AddressCtx | None,
                   other: set[str], source_lang: str, names: Mapping[str, str], version: Any,
                   syl: tuple[int, ...]) -> dict[str, Any]:
    """Câu đã sửa tay trong lô retranslate của approve ma trận (task_params readdress, docs/adr/1033): chỉ đổi
    từ gọi và từ tự xưng theo ma trận mới, giữ lời người dùng viết và vi_edited; không đổi được thì giữ câu
    cũ và gắn flags.address_mismatch."""
    old = str(seg.get("vi") or "")
    src = str(seg.get("text") or "")
    new, ok = readdress(old, src, ctx, other, source_lang, generator=adapter, names=names)
    too_long, too_short = length_flags(new, syl[0], syl[1])
    patch: dict[str, Any] = {
        "vi": new, "translation": {"stale": False, "matrix_version": version},
        "flags": {"address_mismatch": not ok, "too_long": too_long, "too_short": too_short},
    }
    if new != old:
        patch["tts_stale"] = True
        patch["vi_phrases"] = _phrases_patch(adapter, seg, new, source_lang)   # docs/adr/1016
    jobfile.update_segments(job_dir, {sid: patch})
    return {"vi": new, "previous_vi": old, "readdressed": new != old, "address_mismatch": not ok,
            "too_long": too_long, "too_short": too_short, "syllables": count_syllables(new)}


def _shorten(job_dir: Path, cfg: Mapping[str, Any], segment_ids: list[str],
             progress: TaskProgress) -> TaskOutcome:
    """Rút gọn lời Việt từng câu (nút "Rút gọn giúp tôi"), giữ nghĩa và xưng hô theo ma trận, tối đa 2 lần.
    Ghi vi, giữ nguyên vi_edited, tts_stale=true khi vi đổi, tính lại flags.too_long và address_mismatch."""
    job = jobfile.load(job_dir)
    try:
        source_lang: str | None = resolve_source_lang(job, cfg)
    except StageError:
        source_lang = None
    max_cps, glossary = translate_options(cfg)
    sps, min_fill = length_settings(cfg)
    matrix = job.get("address_matrix") if isinstance(job.get("address_matrix"), Mapping) else None
    other = other_terms_for(matrix)
    names = speaker_names(job)
    task_params = cfg.get("task_params") or job.get("task_params") or {}
    primary = _create(cfg["stages"]["translate"])
    adapter = _suggester(cfg, primary) or primary
    if not is_suggester(adapter) and not capabilities_of(adapter).respects_max_chars:
        raise StageError("STAGE_FAILED", "không có adapter dịch nào rút gọn được câu",
                         {"adapter_code": "SHORTEN_UNSUPPORTED", "adapter": getattr(primary, "name", None)})
    _load(adapter)
    try:
        def one(sid: str) -> dict[str, Any]:
            current = jobfile.load(job_dir)
            segs = _ordered(current)
            idx = jobfile.seg_idx(sid)
            seg = jobfile.find_segments(current, [sid])[0]
            old = str(seg.get("vi") or "")
            if not old.strip():
                raise StageError("STAGE_FAILED", f"câu {sid} chưa có lời Việt để rút gọn",
                                 {"adapter_code": "NO_VI", "segment_id": sid})
            params = task_params.get(sid) or {}
            budget = _task_budget(params, "max_chars", sid) or vi_max_chars(seg["start"], seg["end"], max_cps)
            low, high = compute_syllable_budget(seg, sps, min_fill)
            high = _task_budget(params, "max_syllables", sid) or high
            low = min(low, high)
            ctx = build_address_ctx(current).get(idx)
            new = shorten_one(adapter, seg, _neighbors(segs, idx), ctx, high, glossary, names=names,
                              source_lang=source_lang, other_terms=other, min_syllables=low,
                              max_chars=budget)
            mismatch = ctx is not None and source_lang is not None and check_address(
                str(seg.get("text") or ""), new, ctx, other, source_lang)
            still, short = length_flags(new, low, high)
            patch: dict[str, Any] = {"vi": new, "vi_max_syllables": high, "vi_min_syllables": low,
                                     "flags": {"too_long": still, "too_short": short,
                                               "address_mismatch": mismatch}}
            if new != old:
                patch["tts_stale"] = True
                patch["vi_phrases"] = _phrases_patch(adapter, seg, new, source_lang)   # docs/adr/1016
                tr = seg.get("translation")
                if isinstance(tr, Mapping) and "review" in tr:   # đề nghị sửa của lượt soát không còn ứng
                    patch["translation"] = {k: v for k, v in tr.items() if k != "review"}
            jobfile.update_segments(job_dir, {sid: patch})
            return {"vi": new, "previous_vi": old, "still_too_long": still, "too_short": short,
                    "syllables": count_syllables(new)}

        return run_segments("shorten", segment_ids, one, progress, task_params,
                            message="Đã rút gọn {done}/{total} câu")
    finally:
        adapter.unload()


def _task_budget(params: Mapping[str, Any], key: str, sid: str) -> int | None:
    """Ngân sách do API gửi trong task_params của câu: số nguyên, hoặc bảng {seg_id: số} của cả lô
    (dạng {"max_chars": {"seg_00031": 46}} của POST .../shorten)."""
    value = params.get(key)
    if isinstance(value, Mapping):
        value = value.get(sid)
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def _address_suggest(job_dir: Path, cfg: Mapping[str, Any], progress: ProgressFn) -> dict[str, Any]:
    """Gợi ý ma trận xưng hô cho cả job: đầu khâu translate khi chưa có ma trận (docs/adr/1010), hoặc tác vụ
    lẻ address_suggest. Story chưa có hay đã cũ thì đọc hiểu kịch bản trước (docs/adr/1011, "Đọc hiểu kịch
    bản", 30% đầu tiến độ), rồi báo "Phân tích quan hệ giữa các nhân vật" và "Gợi ý cách xưng hô"."""
    job = jobfile.load(job_dir)
    try:
        source_lang = resolve_source_lang(job, cfg)
    except StageError:
        source_lang = str(job.get("source_lang") or "auto")
    window = DEFAULT_WINDOW
    primary = _create(cfg["stages"]["translate"])
    llm = _suggester(cfg, primary)
    if llm is None:
        log.warning("adapter %s không gợi ý được xưng hô và không có adapter mặc định: dùng luật",
                    getattr(primary, "name", "?"))
    else:
        _load(llm)
    try:
        reading = story_enabled(cfg) and is_story_reader(llm) and usable_story(job) is None
        split = SUGGEST_STORY_SHARE if reading else 0.0
        story, story_state = _ensure_story(job_dir, cfg, llm, source_lang, scaled(progress, 0.0, split))
        job = jobfile.load(job_dir)
        segments = [s for s in _ordered(job) if s.get("speaker")]
        speakers = job.get("speakers") or {}
        sub = scaled(progress, split, 1.0)
        try:
            sugg = suggest_address(llm, segments, speakers, source_lang, window=window, progress=sub,
                                   story=story)
        except Exception as e:
            if is_oom(e) or llm is None:
                raise
            log.error("address_suggest bằng %s lỗi (%s), dùng luật lùi", getattr(llm, "name", "?"), e,
                      exc_info=True)
            sugg = suggest_address(None, segments, speakers, source_lang, window=window, progress=sub,
                                   story=story)
            llm_failed = True
        else:
            llm_failed = False
    finally:
        if llm is not None:
            llm.unload()
    with jobfile.edit(job_dir) as current:
        for seg in current.get("segments") or []:
            sid = int(seg["id"])
            if sid in sugg["addressee"]:
                seg["addressee"] = sugg["addressee"][sid]
        for label, rel in sugg["relation"].items():
            sp = (current.get("speakers") or {}).get(label)
            if isinstance(sp, dict):
                sp["relation"] = rel
        current["address_matrix"] = matrix = build_matrix(sugg, current.get("address_matrix"))
    return {"segments": len(sugg["addressee"]), "speakers": len(sugg["relation"]),
            "cells": len(matrix["cells"]), "version": matrix["version"],
            "adapter": getattr(llm, "name", None), "rules_only": llm is None or llm_failed,
            "story": story_state}


__all__ = ["DEGRADED_BATCH_SIZE", "TASKS", "batch_settings", "detect_nonverbal", "length_settings",
           "mark_keep_original", "resolve_source_lang", "run", "run_task", "story_enabled",
           "translate_options"]
