"""Khâu tts, tác vụ synthesize và nghe thử (điểm vào của dubcore.run, mục Giao diện nội bộ).

run(job_dir, cfg, progress): tạo adapter bằng registry.create_from_config("tts", cfg["stages"]["tts"]),
nạp một lần, dựng DurationController(adapter, policy) dùng chung, gom câu theo giọng, chuẩn hoá văn bản
(normalize_vi) rồi sinh từng câu với target = end - start. Câu được sinh khi chưa có tts, tts_stale=true,
tts.hash khác hash mới hoặc thiếu file; only_stale=false thì sinh lại mọi câu chưa sinh trong lượt chạy này
(tts.run_no, để chạy lại sau OOM hay WORKER_LOST vẫn bỏ qua câu đã xong, docs/adr/0175). Ghi tts/{idx}.wav
(WAV mono 24 kHz, đã cắt lặng) và segments[].tts, đặt tts_stale=false, ghi job.json sau mỗi 10 câu. Một câu
lỗi thì khâu failed (TTS_FAILED, details gồm adapter_code và segment_id); câu đã sinh xong được giữ.

run_task("synthesize", ...): sinh lại đúng các câu trong --segments theo task_params (seed, duration_mode,
target_duration, duration_factor), báo segment_done/segment_failed từng câu.
run_preview(task_file, cfg, progress): nghe thử theo file task, chiến lược none (target=None), báo task_done
kèm duration.

Mẫu giọng được điều kiện hoá trước khi sinh (stages.tts.ref_conditioning, dubcore.tts.ref_condition,
docs/adr/0996): refs/SPK_n.cond.wav (rút lặng, chuẩn hoá độ to, ghép thêm câu nói liền mạch của nhân vật khi
mẫu thưa lời), refs/lines/{idx}.cond.wav và refs/voice_<id>.cond.wav chỉ rút lặng. tts.hash dùng băm của file
đã điều kiện hoá; seg.tts.meta ghi ref_file, ref_activity, ref_speech_s, ref_augmented. Câu dùng mẫu theo câu
mà model không tự dừng thì sinh lại bằng mẫu nhân vật đã điều kiện hoá (extra retry_ref của
DurationController).
"""

from __future__ import annotations

import json
import logging
import math
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

from dubcore.core import jobfile, registry
from dubcore.core.audio_utils import ensure_wav_format, estimate_speech_seconds
from dubcore.core.interfaces import (
    AdapterError,
    ProgressFn,
    Stage,
    StageError,
    TaskProgress,
    TTSRequest,
    VoiceRef,
    free_cuda,
    is_oom,
)
from dubcore.core.progress import emit_metrics
from dubcore.core.stage_api import TaskOutcome, run_items, run_segments
from dubcore.core.timing import speech_target_seconds
from dubcore.translate.budget import count_syllables
from dubcore.tts.duration import RETRY_REF_KEY, DurationController, DurationPolicy, policy_from_options
from dubcore.tts.hashing import checkpoint_id, tts_hash
from dubcore.tts.ref_condition import Conditioned, RefConditioning, cond_path_for, condition_ref
from dubcore.tts.refs import (
    LineRefPolicy,
    RefChoice,
    choose_ref,
    file_digest,
    guess_lang,
    overlapping_ids,
    require_voice_support,
    segment_overlaps,
)
from dubcore.tts.vi_normalize import normalize_vi

log = logging.getLogger(__name__)

OUTPUT_SR = 24_000               # tts/{idx}.wav: WAV mono 24 kHz
SAVE_EVERY = 10                  # ghi job.json sau mỗi 10 câu
DEFAULT_MAX_ATEMPO = 1.3
DURATION_MODES = (1, 2, 3)
_WORD = re.compile(r"\w", re.UNICODE)
# Khoá meta của DurationController/adapter đã đưa lên cấp trên của seg.tts, không chép lại vào tts.meta.
_PROMOTED = {"fit_error", "total_speedup", "stretch", "too_long", "duration_factor", "adapter"}


@dataclass
class Synth:
    """Những gì một lượt sinh giọng (khâu, synthesize, preview) dùng chung."""

    job_dir: Path | None
    adapter: Any
    ctrl: DurationController
    policy: DurationPolicy
    preset: str
    checkpoint: str
    stage_seed: int | None
    duration_mode: int
    max_atempo: float
    max_cps: float | None
    voices_dir: Path | None
    run_no: int
    line_policy: LineRefPolicy
    ref_cond: RefConditioning = field(default_factory=RefConditioning)
    cond_cache: dict[tuple[str, str, bool], Conditioned | None] = field(default_factory=dict)


def _int_or_none(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _duration_mode(value: Any) -> int:
    mode = _int_or_none(value)
    if mode is None or mode not in DURATION_MODES:
        raise StageError("TTS_FAILED", f"duration_mode {value!r} không hợp lệ (1, 2 hoặc 3)",
                         {"adapter_code": "INVALID_DURATION_MODE"})
    return mode


def build_synth(cfg: Mapping[str, Any], job: Mapping[str, Any] | None, job_dir: Path | None) -> Synth:
    """Tạo adapter (chưa nạp) và DurationController theo cfg của dubcore.run."""
    st = cfg["stages"]["tts"]
    options = cfg.get("options") or {}
    adapter: Any = registry.create_from_config(Stage.TTS, st)
    policy = policy_from_options(st, options)
    ctrl = DurationController(adapter, policy,
                              estimate=lambda t: estimate_speech_seconds(t, policy.sec_per_syllable,
                                                                         normalize=normalize_vi))
    tts_opts = options.get("tts") or {}
    mix_opts = options.get("mix") or {}
    max_atempo = mix_opts.get("max_atempo")
    max_cps = (options.get("translation") or {}).get("max_chars_per_second")
    run = cfg.get("run") or {}
    voices = (cfg.get("paths") or {}).get("voices_dir")
    return Synth(
        job_dir=job_dir, adapter=adapter, ctrl=ctrl, policy=policy,
        preset=str(cfg.get("preset") or st.get("adapter")), checkpoint=checkpoint_id(st),
        stage_seed=_int_or_none(st.get("seed")),
        duration_mode=_duration_mode(tts_opts.get("duration_mode", 2)),
        max_atempo=float(max_atempo) if isinstance(max_atempo, (int, float)) else DEFAULT_MAX_ATEMPO,
        max_cps=float(max_cps) if isinstance(max_cps, (int, float)) and max_cps > 0 else None,
        voices_dir=Path(voices) if voices else None,
        run_no=int(run.get("run_no") or (job or {}).get("run_no") or 1),
        line_policy=LineRefPolicy.from_cfg(st),
        ref_cond=RefConditioning.from_cfg(st),
    )


def _load(synth: Synth) -> None:
    t0 = time.monotonic()
    synth.adapter.load()
    emit_metrics(load_s=round(time.monotonic() - t0, 2), adapter=synth.preset)


def _after_line() -> None:
    """Bảng "Chạy model trên GPU": sinh từng câu, xoá cache CUDA sau mỗi câu (chỉ khi torch đã nạp)."""
    if "torch" in sys.modules:
        free_cuda()


def slot_seconds(seg: Mapping[str, Any]) -> float:
    """Độ dài mục tiêu của giọng Việt (giây, làm tròn 10 ms): cửa sổ nói thật của câu gốc theo mốc từng từ, từ
    từ đầu tiên tới từ cuối (dubcore.core.timing, docs/adr/1008); không có mốc từ thì end - start."""
    if round(float(seg["end"]) - float(seg["start"]), 2) <= 0:
        raise AdapterError("INVALID_TARGET_DURATION", f"câu {seg.get('id')}: end <= start")
    return speech_target_seconds(seg)


def planned_speed(duration: float, target: float, pre_speed: float, max_atempo: float,
                  max_total_speedup: float) -> float:
    """atempo dự kiến cho mix: min(max_atempo, max_total_speedup / pre_speed, max(1.0, duration / target)),
    làm tròn xuống 4 chữ số để tích với pre_speed không vượt ngân sách."""
    value = min(max_atempo, max_total_speedup / max(1.0, pre_speed), max(1.0, duration / target))
    return max(1.0, math.floor(value * 1e4 + 1e-6) / 1e4)


def source_lang_of(job: Mapping[str, Any], cfg: Mapping[str, Any]) -> str:
    options = cfg.get("options") or {}
    for cand in (job.get("source_lang"), job.get("detected_lang"), options.get("source_lang")):
        if cand in ("en", "zh", "vi"):
            return str(cand)
    return "en"


def _meta(res_meta: Mapping[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in res_meta.items():
        if k in _PROMOTED:
            continue
        if isinstance(v, (str, int, float, bool)) or v is None:
            out[k] = v
    return out


def synthesize_line(synth: Synth, seg: Mapping[str, Any], choice: RefChoice, target: float, *,
                    duration_mode: int, seed: int | None, hash_value: str,
                    duration_factor: float | None = None) -> dict[str, Any]:
    """Sinh tts/{idx}.wav cho một câu và trả khối seg.tts (mục Giao diện nội bộ, dubcore.tts.run)."""
    assert synth.job_dir is not None
    idx = int(seg["id"])
    sid = jobfile.seg_id(idx)
    out = synth.job_dir / jobfile.tts_rel(idx)
    out.parent.mkdir(parents=True, exist_ok=True)
    text = normalize_vi(str(seg.get("vi") or ""))
    if not _WORD.search(text):
        raise StageError("TTS_FAILED", f"Câu {sid} không có chữ nào để đọc",
                         {"adapter_code": "EMPTY_TEXT", "segment_id": sid})
    extra: dict[str, Any] = {}
    if choice.speaker_ref is not None:
        extra[RETRY_REF_KEY] = choice.speaker_ref
    req = TTSRequest(text=text, out_path=out, lang="vi", ref=choice.ref, seed=seed, extra=extra)
    res = synth.ctrl.synthesize(req, target, duration_mode=duration_mode, duration_factor=duration_factor)
    if Path(res.wav_path) != out:
        Path(res.wav_path).replace(out)
    ensure_wav_format(out, OUTPUT_SR, 1)
    duration = float(res.duration)
    stretch = float(res.meta.get("stretch", 1.0))
    total = float(res.meta.get("total_speedup", 1.0))
    # pre_speed: mọi phần tăng tốc đã dùng ở khâu tts = speed của núm × tốc độ ngầm của native × post_stretch,
    # đúng bằng total_speedup để mix không vượt ngân sách 1,3 (docs/adr/0176).
    pre_speed = total
    speed = planned_speed(duration, target, pre_speed, synth.max_atempo, synth.policy.max_total_speedup)
    overflow = round(max(0.0, duration / speed - target), 2)
    block: dict[str, Any] = {
        "audio": jobfile.tts_rel(idx),
        "adapter": synth.preset,
        "duration": round(duration, 2),
        "target_duration": round(target, 2),
        "duration_mode": duration_mode,
        "strategy": res.strategy,
        "control": res.control.value,
        "pre_speed": round(pre_speed, 4),
        "speed": speed,
        "total_speedup": round(total, 4),
        "stretch": round(stretch, 4),
        "fit_error": res.meta.get("fit_error", round(duration / target - 1.0, 4)),
        "overflow_sec": overflow if overflow >= 0.01 else 0.0,
        "attempts": int(res.attempts),
        "seed": seed,
        "hash": hash_value,
        "too_long": bool(res.meta.get("too_long", False)),
        "run_no": synth.run_no,
    }
    if duration_factor is not None:
        block["duration_factor"] = float(duration_factor)
    if choice.info is not None:
        block["ref"] = dict(choice.info)
    meta = _meta(res.meta)
    ref_meta = choice.extra.get("speaker_cond" if meta.get("retry_ref_used") else "cond")
    if isinstance(ref_meta, Mapping):
        meta.update(ref_meta)
    elif choice.ref is not None:
        meta["ref_file"] = choice.hash_path
    if meta:
        block["meta"] = meta
    return block


def _too_long_flag(seg: Mapping[str, Any], block: Mapping[str, Any]) -> bool:
    """Lời dài hơn ngân sách (theo âm tiết khi job.json có vi_max_syllables, docs/adr/0993; job cũ theo ký tự)
    hoặc giọng vẫn dài hơn khe sau khi dùng hết ngân sách tăng tốc."""
    vi = seg.get("vi")
    syllables, chars = seg.get("vi_max_syllables"), seg.get("vi_max_chars")
    if isinstance(syllables, int) and not isinstance(syllables, bool):
        by_text = isinstance(vi, str) and count_syllables(vi) > syllables
    else:
        by_text = isinstance(chars, int) and isinstance(vi, str) and len(vi) > chars
    return bool(by_text or block.get("too_long"))


def _segment_error(exc: BaseException, sid: str) -> BaseException:
    """Gắn segment_id vào lỗi của một câu; lỗi không phân loại thành TTS_FAILED (adapter_code = tên lớp)."""
    if is_oom(exc):
        return exc
    if isinstance(exc, AdapterError):
        exc.details.setdefault("segment_id", sid)
        return exc
    return StageError("TTS_FAILED", f"Câu {sid}: {type(exc).__name__}: {exc}",
                      {"adapter_code": type(exc).__name__, "segment_id": sid})


def _choice_for(synth: Synth, seg: Mapping[str, Any], speakers: Mapping[str, Any], source_lang: str,
                overlap_ids: set[int] | None, job: Mapping[str, Any] | None = None) -> RefChoice:
    assert synth.job_dir is not None
    try:
        choice = choose_ref(synth.job_dir, seg, speakers, synth.adapter.capabilities, synth.preset,
                            source_lang, synth.voices_dir, policy=synth.line_policy,
                            overlap=segment_overlaps(seg, overlap_ids))
    except Exception as e:
        err = _segment_error(e, jobfile.seg_id(int(seg["id"])))
        if err is e:
            raise
        raise err from e
    return _conditioned_choice(synth, choice, speakers, job or {}, overlap_ids)


def _condition(synth: Synth, ref: VoiceRef, out: Path, *, label: str | None, speakers: Mapping[str, Any],
               job: Mapping[str, Any], overlap_ids: set[int] | None, augment: bool) -> Conditioned | None:
    """Điều kiện hoá một mẫu (nhớ trong lượt chạy theo file mẫu và nội dung). Lỗi thì dùng mẫu gốc."""
    assert synth.job_dir is not None
    key = (str(Path(ref.wav_path).resolve()), file_digest(ref.wav_path), augment)
    if key in synth.cond_cache:
        return synth.cond_cache[key]
    result: Conditioned | None = None
    try:
        spans: list[tuple[float, float]] = []
        speaker = speakers.get(label or "") if label else None
        if isinstance(speaker, Mapping):
            spans = [(float(x["start"]), float(x["end"])) for x in speaker.get("ref_spans") or []
                     if isinstance(x, Mapping) and isinstance(x.get("start"), (int, float))
                     and isinstance(x.get("end"), (int, float))]
        vocals: Path | None = None
        if augment:
            try:
                vocals = jobfile.abs_path(synth.job_dir, str(job.get("vocals") or jobfile.VOCALS))
            except jobfile.JobFileError:
                vocals = None
        segments = [s for s in job.get("segments") or [] if isinstance(s, Mapping)]
        result = condition_ref(ref, out, synth.ref_cond, label=label, segments=segments, vocals=vocals,
                               exclude_spans=spans,
                               overlap_ids=(overlap_ids if overlap_ids is not None
                                            else overlapping_ids(segments)),
                               augment=augment)
    except Exception as e:   # mẫu lặng hẳn, ffmpeg lỗi...: giữ hành vi cũ (mẫu gốc), không làm hỏng câu
        if is_oom(e):
            raise
        log.warning("không điều kiện hoá được mẫu giọng %s, dùng mẫu gốc: %s", ref.wav_path, e)
    synth.cond_cache[key] = result
    return result


def _conditioned_choice(synth: Synth, choice: RefChoice, speakers: Mapping[str, Any], job: Mapping[str, Any],
                        overlap_ids: set[int] | None) -> RefChoice:
    """Thay mẫu của lựa chọn bằng bản đã điều kiện hoá (docs/adr/0996): mẫu nhân vật được ghép thêm câu khi
    thưa lời; mẫu theo câu và giọng thư viện chỉ rút lặng. Hash theo băm file đã điều kiện hoá."""
    if not synth.ref_cond.enabled or choice.ref is None or synth.job_dir is None:
        return choice
    job_dir = synth.job_dir
    src = Path(choice.ref.wav_path)
    line = bool(choice.info and choice.info.get("source") == "line")
    if choice.voice_mode == "voice":
        out, augment = cond_path_for(job_dir, src, voice_id=choice.voice_id), False
    else:
        out, augment = cond_path_for(job_dir, src), not line
    cond = _condition(synth, choice.ref, out, label=choice.label, speakers=speakers, job=job,
                      overlap_ids=overlap_ids, augment=augment)
    speaker_ref = choice.speaker_ref
    extra = dict(choice.extra)
    if speaker_ref is not None:   # mẫu dự phòng khi sinh lại câu chạm trần: mẫu nhân vật đã điều kiện hoá
        spk = _condition(synth, speaker_ref, cond_path_for(job_dir, Path(speaker_ref.wav_path)),
                         label=choice.label, speakers=speakers, job=job, overlap_ids=overlap_ids,
                         augment=True)
        if spk is not None:
            speaker_ref = spk.ref
            extra["speaker_cond"] = spk.meta(job_dir)
    if cond is None:
        return RefChoice(ref=choice.ref, voice_mode=choice.voice_mode, hash_path=choice.hash_path,
                         digest=choice.digest, info=choice.info, extra=extra, speaker_ref=speaker_ref,
                         label=choice.label, voice_id=choice.voice_id)
    extra["cond"] = cond.meta(job_dir)
    return RefChoice(ref=cond.ref, voice_mode=choice.voice_mode, hash_path=choice.hash_path,
                     digest=file_digest(cond.path), info=choice.info, extra=extra, speaker_ref=speaker_ref,
                     label=choice.label, voice_id=choice.voice_id)


def _hash_for(synth: Synth, seg: Mapping[str, Any], choice: RefChoice, target: float, mode: int,
              seed: int | None) -> str:
    return tts_hash(vi=str(seg.get("vi") or ""), voice_mode=choice.voice_mode, ref_path=choice.hash_path,
                    ref_digest=choice.digest, target_duration=target, duration_mode=mode,
                    adapter=synth.preset, checkpoint=synth.checkpoint, seed=seed)


def _voice_order(seg: Mapping[str, Any], speakers: Mapping[str, Any]) -> tuple[Any, ...]:
    """Gom câu theo giọng: nhân vật (SPK_n theo số), chế độ giọng, rồi thời gian."""
    label = str(seg.get("speaker") or "")
    m = re.fullmatch(r"SPK_(\d+)", label)
    sp = speakers.get(label) or {}
    return (int(m.group(1)) if m else 1 << 30, label, str(sp.get("voice_mode") or ""),
            str(sp.get("voice_id") or ""), float(seg["start"]), int(seg["id"]))


def run(job_dir: Path, cfg: dict[str, Any], progress: ProgressFn) -> None:
    """Khâu tts (mục Giao diện nội bộ, dubcore.tts.run)."""
    job_dir = Path(job_dir)
    job = jobfile.load(job_dir)
    synth = build_synth(cfg, job, job_dir)
    caps = synth.adapter.capabilities
    speakers = job.get("speakers") or {}
    all_segments = [s for s in job.get("segments") or [] if isinstance(s, dict)]
    # Câu keep_original (câu không lời, docs/adr/0997) không lồng tiếng: khâu mix phát lại giọng gốc.
    kept = {int(s["id"]) for s in all_segments if s.get("keep_original")}
    with_vi = [s for s in all_segments if isinstance(s.get("vi"), str) and s["vi"].strip()
               and int(s["id"]) not in kept]
    has_vi = {int(s["id"]) for s in with_vi}
    missing = [jobfile.seg_id(int(s["id"])) for s in all_segments
               if int(s["id"]) not in has_vi and int(s["id"]) not in kept]
    if missing:
        log.warning("tts: %d câu chưa có lời tiếng Việt, bỏ qua: %s", len(missing), ", ".join(missing[:10]))
    # clone_per_line cần capabilities.clone_per_line, kể cả với adapter không clone (mms_tts_vie): từ chối
    # bằng INVALID_ADAPTER_PARAMS trước khi nạp model (mục Kiểm thử chung, docs/adr/0176, 0192)
    require_voice_support(caps, speakers, sorted({str(s.get("speaker")) for s in with_vi}), synth.preset)
    source_lang = source_lang_of(job, cfg)
    only_stale = bool((cfg.get("run") or {}).get("only_stale", False))
    overlap_ids = overlapping_ids(all_segments)
    todo: list[tuple[dict[str, Any], RefChoice, float, str]] = []
    for seg in with_vi:
        choice = _choice_for(synth, seg, speakers, source_lang, overlap_ids, job)
        target = slot_seconds(seg)
        prev = seg.get("tts") if isinstance(seg.get("tts"), Mapping) else None
        prev_seed = _int_or_none(prev.get("seed")) if prev else None
        # Hạt giống "dính" theo câu: câu đã có giọng (kể cả do synthesize chọn seed khác) được so hash bằng
        # seed của chính nó, nên "Tạo lại video" không thay mất bản người dùng đã chọn (docs/adr/0175).
        check_seed = prev_seed if prev is not None and prev_seed is not None else synth.stage_seed
        expected = _hash_for(synth, seg, choice, target, synth.duration_mode, check_seed)
        audio_rel = prev.get("audio") if prev is not None else None
        audio_ok = isinstance(audio_rel, str) and _audio_exists(job_dir, audio_rel)
        fresh = (prev is not None and not seg.get("tts_stale") and prev.get("hash") == expected and audio_ok)
        if fresh and prev is not None and (only_stale or _int_or_none(prev.get("run_no")) == synth.run_no):
            continue
        new_hash = _hash_for(synth, seg, choice, target, synth.duration_mode, synth.stage_seed)
        todo.append((seg, choice, target, new_hash))
    total = len(todo)
    log.info("tts: %d câu có lời Việt, sinh %d (only_stale=%s, run_no=%d, adapter %s, mức %d)",
             len(with_vi), total, only_stale, synth.run_no, synth.preset, synth.duration_mode)
    if not total:
        progress(1.0, "Không có câu nào cần sinh lại")
        return
    todo.sort(key=lambda t: _voice_order(t[0], speakers))
    progress(0.0, f"Đã sinh 0/{total} câu")
    _load(synth)
    pending: dict[str | int, dict[str, Any]] = {}

    def flush() -> None:
        if pending:
            jobfile.update_segments(job_dir, dict(pending))
            pending.clear()

    try:
        for done, (seg, choice, target, new_hash) in enumerate(todo, start=1):
            sid = jobfile.seg_id(int(seg["id"]))
            try:
                block = synthesize_line(synth, seg, choice, target, duration_mode=synth.duration_mode,
                                        seed=synth.stage_seed, hash_value=new_hash)
            except Exception as e:
                flush()
                err = _segment_error(e, sid)
                if err is e:
                    raise
                raise err from e
            pending[sid] = {"tts": block, "tts_stale": False,
                            "flags": {"too_long": _too_long_flag(seg, block)}}
            if len(pending) >= SAVE_EVERY:
                flush()
            progress(done / total, f"Đã sinh {done}/{total} câu")
            _after_line()
        flush()
    finally:
        synth.adapter.unload()


def _audio_exists(job_dir: Path, rel: str) -> bool:
    try:
        return jobfile.abs_path(job_dir, rel).is_file()
    except jobfile.JobFileError:
        return False


def run_task(task: str, job_dir: Path, cfg: dict[str, Any], segment_ids: list[str],
             progress: TaskProgress) -> TaskOutcome:
    """Tác vụ synthesize: sinh lại đúng các câu trong --segments theo task_params từng câu."""
    if task != "synthesize":
        raise StageError("TTS_FAILED", f"tác vụ {task} không thuộc khâu tts",
                         {"adapter_code": "UNKNOWN_TASK"})
    job_dir = Path(job_dir)
    job = jobfile.load(job_dir)
    synth = build_synth(cfg, job, job_dir)
    task_params: Mapping[str, Any] = cfg.get("task_params") or job.get("task_params") or {}
    _load(synth)
    try:
        def one(sid: str) -> dict[str, Any]:
            current = jobfile.load(job_dir)
            seg = jobfile.find_segments(current, [sid])[0]
            if seg.get("keep_original") or not isinstance(seg.get("vi"), str) or not seg["vi"].strip():
                raise StageError("TTS_FAILED", f"Câu {sid} chưa có lời tiếng Việt",
                                 {"adapter_code": "NO_VI", "segment_id": sid})
            params = task_params.get(sid) or {}
            target = params.get("target_duration")
            target = round(float(target), 2) if isinstance(target, (int, float)) and target > 0 \
                else slot_seconds(seg)
            mode = _duration_mode(params.get("duration_mode", synth.duration_mode))
            seed = _int_or_none(params.get("seed")) if "seed" in params else synth.stage_seed
            factor = params.get("duration_factor")
            factor = float(factor) if isinstance(factor, (int, float)) else None
            choice = _choice_for(synth, seg, current.get("speakers") or {}, source_lang_of(current, cfg),
                                 overlapping_ids(current.get("segments") or []), current)
            block = synthesize_line(synth, seg, choice, target, duration_mode=mode, seed=seed,
                                    hash_value=_hash_for(synth, seg, choice, target, mode, seed),
                                    duration_factor=factor)
            jobfile.update_segments(job_dir, {sid: {"tts": block, "tts_stale": False,
                                                    "flags": {"too_long": _too_long_flag(seg, block)}}})
            _after_line()
            return {"duration": block["duration"], "audio": block["audio"], "target_duration": target,
                    "speed": block["speed"], "overflow_sec": block["overflow_sec"],
                    "too_long": block["too_long"]}

        return run_segments("synthesize", segment_ids, one, progress, task_params,
                            message="Đã sinh {done}/{total} câu")
    finally:
        synth.adapter.unload()


# ---- nghe thử ----

def _roots(cfg: Mapping[str, Any]) -> list[Path]:
    paths = cfg.get("paths") or {}
    roots = [Path(str(paths[k])).resolve() for k in ("data_dir", "jobs_dir", "voices_dir") if paths.get(k)]
    return roots


def safe_path(value: Any, roots: Sequence[Path], *, must_exist: bool, what: str) -> Path:
    """Đường dẫn trong file task nghe thử phải tuyệt đối và nằm dưới thư mục dữ liệu (paths.data_dir,
    jobs_dir, voices_dir), vì đường dẫn file luôn do runner suy từ ID, không nhận từ client."""
    if not isinstance(value, str) or not value.strip():
        raise StageError("TTS_FAILED", f"File task nghe thử thiếu {what}", {"adapter_code": "INVALID_PATH"})
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise StageError("TTS_FAILED", f"{what} phải là đường dẫn tuyệt đối: {value}",
                         {"adapter_code": "INVALID_PATH"})
    resolved = path.resolve()
    if not any(resolved == r or r in resolved.parents for r in roots):
        raise StageError("TTS_FAILED", f"{what} nằm ngoài thư mục dữ liệu: {value}",
                         {"adapter_code": "INVALID_PATH"})
    if must_exist and not resolved.is_file():
        raise StageError("TTS_FAILED", f"Không có file {what}: {value}",
                         {"adapter_code": "REF_AUDIO_MISSING"})
    return resolved


def run_preview(task_file: Path, cfg: dict[str, Any], progress: TaskProgress) -> TaskOutcome:
    """Nghe thử: mỗi mục {task_id, text, ref_audio, ref_text, seed, out} sinh một file bằng chiến lược none
    (DurationController.synthesize với target=None), đổi về WAV mono 24 kHz, báo task_done kèm duration."""
    task_file = Path(task_file)
    task = json.loads(task_file.read_text(encoding="utf-8"))
    items = [it for it in task.get("items") or [] if isinstance(it, Mapping)]
    synth = build_synth(cfg, None, None)
    caps = synth.adapter.capabilities
    roots = _roots(cfg)
    _load(synth)
    try:
        def one(item: Mapping[str, Any]) -> dict[str, Any]:
            text = normalize_vi(str(item.get("text") or ""))
            if not _WORD.search(text):
                raise StageError("TTS_FAILED", "Câu nghe thử không có chữ nào để đọc",
                                 {"adapter_code": "EMPTY_TEXT"})
            out = safe_path(item.get("out"), roots, must_exist=False, what="out")
            if out.suffix.lower() != ".wav":
                raise StageError("TTS_FAILED", f"out phải là file .wav: {out}",
                                 {"adapter_code": "INVALID_PATH"})
            ref: VoiceRef | None = None
            if caps.clone:
                ref_path = safe_path(item.get("ref_audio"), roots, must_exist=True, what="ref_audio")
                ref_text = item.get("ref_text") if isinstance(item.get("ref_text"), str) else ""
                lang = item.get("ref_lang") or guess_lang(ref_text) or "vi"
                ref = VoiceRef(wav_path=ref_path, text=ref_text or "", lang=str(lang))
            seed = _int_or_none(item.get("seed")) if "seed" in item else synth.stage_seed
            out.parent.mkdir(parents=True, exist_ok=True)
            cond_tmp: Path | None = None
            if ref is not None and synth.ref_cond.enabled:
                # nghe thử cũng dùng mẫu đã rút lặng, chuẩn hoá (không ghép thêm câu: không có job), file tạm
                cond_tmp = out.with_name(out.stem + ".ref.wav")
                try:
                    ref = condition_ref(ref, cond_tmp, synth.ref_cond, augment=False).ref
                except Exception as e:
                    if is_oom(e):
                        raise
                    log.warning("không điều kiện hoá được mẫu nghe thử %s: %s", ref.wav_path, e)
            req = TTSRequest(text=text, out_path=out, lang="vi", ref=ref, seed=seed)
            try:
                res = synth.ctrl.synthesize(req, None)
            finally:
                if cond_tmp is not None:
                    cond_tmp.unlink(missing_ok=True)
                    cond_tmp.with_suffix(".json").unlink(missing_ok=True)
            if Path(res.wav_path) != out:
                Path(res.wav_path).replace(out)
            ensure_wav_format(out, OUTPUT_SR, 1)
            _after_line()
            return {"duration": round(float(res.duration), 2), "out": str(out), "adapter": synth.preset}

        return run_items(items, one, progress, stage=Stage.TTS)
    finally:
        synth.adapter.unload()


__all__ = [
    "OUTPUT_SR", "SAVE_EVERY", "Synth", "build_synth", "planned_speed", "run", "run_preview", "run_task",
    "safe_path", "slot_seconds", "synthesize_line",
]
