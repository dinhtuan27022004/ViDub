"""Khâu tts, tác vụ synthesize và nghe thử (điểm vào của dubcore.run, mục Giao diện nội bộ).

run(job_dir, cfg, progress): tạo adapter bằng registry.create_from_config("tts", cfg["stages"]["tts"]),
nạp một lần, dựng DurationController(adapter, policy) dùng chung, gom câu theo giọng, chuẩn hoá văn bản
(normalize_vi) rồi sinh từng câu với target = end - start. Câu nói theo cụm (từ hai cụm lời gốc,
docs/adr/1016)
được đọc một lần với dấu phẩy ở ranh giới các đoạn vi_phrases, khe là tổng thời gian nói của các cụm, rồi file
được cắt thành mảnh (dubcore.tts.pieces): seg.tts.pieces [{start, end, file_start, file_end, text}] và
seg.tts.split_mode; khâu mix đặt từng mảnh tại chỗ cụm gốc bắt đầu. Câu được sinh khi chưa có tts,
tts_stale=true,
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

Nghe lại giọng Việt (stages.tts.verify, dubcore.tts.verify, docs/adr/1014): giám khảo ASR nạp một lần sau
model TTS, chép lại từng nhóm 10 câu vừa sinh theo lô và đo CER so với lời Việt. Câu chưa khớp lời được sinh
lại (seed khác, xen kẽ mẫu dự phòng nếu có; mỗi lần sinh vẫn qua DurationController nên vẫn khớp khe) tới tổng
max_attempts lần, giữ lần CER thấp nhất (hoà thì lần khớp khe hơn); seg.tts.seed và tts.hash theo seed của
lần được giữ để chạy lại không sinh lại câu đó. Ghi seg.tts.verify và flags.voice_mismatch (vẫn chưa khớp sau
mọi lần); câu bỏ qua theo hash giữ nguyên kết quả cũ. Giám khảo lỗi thì chỉ cảnh báo, khâu chạy tiếp không
nghe lại. Cuối khâu gửi metrics verify_* (số câu chấm, sinh lại, còn lệch, CER trung bình, thời gian).

Mẫu cảm xúc theo câu (stages.tts.emotion, dubcore.tts.emotion, docs/adr/1020): với adapter có
capabilities.emotion_ref, mỗi câu gửi kèm đoạn vocals gốc của chính câu (refs/emo/{idx}.wav) qua
TTSRequest.extra để giọng Việt theo cảm xúc diễn viên, còn âm sắc vẫn theo mẫu giọng. Ghi seg.tts.emotion
({audio, alpha} hoặc {fallback}); mẫu cảm xúc và alpha vào tts.hash khi câu có mẫu.
"""

from __future__ import annotations

import json
import logging
import math
import re
import sys
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from dubcore.core import jobfile, registry
from dubcore.core.audio_utils import ensure_wav_format, estimate_speech_seconds
from dubcore.core.crosstalk import annotate_rooms, crosstalk_ids, overlap_spans
from dubcore.core.interfaces import (
    EMOTION_ALPHA_KEY,
    EMOTION_REF_KEY,
    GENERATION_KEY,
    AdapterError,
    ProgressFn,
    Stage,
    StageError,
    TaskProgress,
    TTSRequest,
    TTSResult,
    VoiceRef,
    free_cuda,
    is_oom,
)
from dubcore.core.progress import emit_metrics
from dubcore.core.stage_api import TaskOutcome, run_items, run_segments
from dubcore.core.timing import Phrase, phrases, segment_speech_window, speech_target_seconds
from dubcore.translate.budget import count_syllables
from dubcore.tts.duration import RETRY_REF_KEY, DurationController, DurationPolicy, policy_from_options
from dubcore.tts.emotion import (
    EmotionPolicy,
    IntenseRef,
    build_intense_ref,
    build_soft_ref,
    emotion_ref,
    neighbor_bounds,
)
from dubcore.tts.hashing import checkpoint_id, tts_hash
from dubcore.tts.intensity import job_intensity, measure_lines, quieter_than_ref
from dubcore.tts.pieces import phrase_parts, pieces_block, tts_text
from dubcore.tts.ref_condition import Conditioned, RefConditioning, cond_path_for, condition_ref, looped_ref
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
from dubcore.tts.verify import (
    Check,
    Verifier,
    VerifyConfig,
    best_index,
    retake_changes,
    retake_plan,
    verify_block,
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
    verifier: Verifier = field(default_factory=lambda: Verifier(VerifyConfig()))
    emotion: EmotionPolicy = field(default_factory=EmotionPolicy)
    emo_plan: _EmotionPlan | None = None
    mixed_ids: set[int] = field(default_factory=set)   # câu lẫn giọng hai người, không ghép mẫu (ADR 1039)
    borrow_max_s: float = 0.4     # stages.tts.borrow_max_s: lấn khoảng trống sau câu (ADR 1025), 0 là tắt


@dataclass
class _EmotionPlan:
    """Độ mạnh các câu và mẫu giọng mạnh của từng nhân vật trong một lượt chạy (docs/adr/1022)."""

    z: dict[int, float]
    bounds: dict[int, tuple[float, float]] = field(default_factory=dict)   # biên câu bên cạnh (câu ngắn)
    intense: dict[str, IntenseRef | None] = field(default_factory=dict)
    below: dict[int, float] = field(default_factory=dict)            # dB nhỏ hơn mẫu thường (ADR 1039)
    soft: dict[str, IntenseRef | None] = field(default_factory=dict)


@dataclass
class _Take:
    """Một lần sinh của câu: kết quả của DurationController, seed, có dùng mẫu dự phòng không, file wav đang ở
    đâu (tts/{idx}.wav, hoặc tts/tmp/{idx}.take{n}.wav khi đã có lần sinh sau) và kết quả chấm."""

    res: TTSResult
    seed: int | None
    fallback_ref: bool
    path: Path
    check: Check | None = None
    changes: dict[str, float] = field(default_factory=dict)   # thay đổi của lần sinh lại (verify.retakes)
    emotion_alpha: float | None = None                        # alpha cảm xúc thật đã dùng (None: không mẫu)


@dataclass
class _Line:
    """Một câu cần sinh trong lượt chạy cùng các lần sinh đã có."""

    seg: Mapping[str, Any]
    choice: RefChoice
    target: float
    mode: int
    seed: int | None
    factor: float | None = None
    takes: list[_Take] = field(default_factory=list)
    parts: list[str] | None = None        # câu nói theo cụm: các đoạn Việt (docs/adr/1016)
    found: list[Phrase] | None = None     # ... và các cụm gốc tương ứng

    @property
    def text(self) -> str:
        """Lời đưa cho TTS: câu nói theo cụm thì các đoạn nối bằng dấu phẩy, không thì vi."""
        return tts_text(self.parts) if self.parts else str(self.seg.get("vi") or "")

    @property
    def sid(self) -> str:
        return jobfile.seg_id(int(self.seg["id"]))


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
        verifier=Verifier.from_cfg(st, cfg.get("paths")),
        emotion=EmotionPolicy.from_cfg(st),
        borrow_max_s=max(0.0, float(st.get("borrow_max_s", BORROW_MAX_S))),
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


PHRASE_PAUSE_S = 0.2          # câu nói theo cụm: khoảng ngừng tính cho mỗi ranh giới cụm trong khe của TTS
BORROW_MAX_S = 0.4            # câu dài hơn khe được lấn tối đa chừng này vào khoảng trống sau (docs/adr/1025)
BORROW_GUARD_S = 0.15         # ... và dừng trước câu kế tiếp ít nhất chừng này
CROSSTALK_SLACK = 1.2         # câu nói chồng: khe rộng hơn ước lượng chừng này lần (docs/adr/1039)
UTTERANCE_OVERHEAD_S = 0.25   # phần mở, dứt của một lần nói cộng vào ước lượng theo âm tiết khi xét lấn


def phrased(seg: Mapping[str, Any]) -> tuple[list[str] | None, list[Phrase] | None, float | None]:
    """(đoạn Việt, cụm gốc, khe) của câu nói theo cụm (docs/adr/1016): khe là tổng thời gian nói của các cụm
    lời gốc cộng PHRASE_PAUSE_S mỗi ranh giới, vì khoảng ngừng của diễn viên được khâu mix trả lại khi đặt
    từng mảnh. Các cụm trả về đã gộp ở chỗ câu Việt không tự nhiên ngừng (tts.pieces.natural_parts,
    docs/adr/1025); khe vẫn tính trên các cụm gốc chưa gộp. Câu không còn từ hai cụm trả (None, None,
    None)."""
    got = phrase_parts(seg)
    if got is None:
        return None, None, None
    parts, found = got
    raw = phrases(seg) or list(found)
    target = sum(p.duration for p in raw) + PHRASE_PAUSE_S * (len(raw) - 1)
    return parts, found, round(max(0.2, target), 2)


def borrowed_target(seg: Mapping[str, Any], target: float, estimate_s: float,
                    segments: Sequence[Mapping[str, Any]], max_s: float = BORROW_MAX_S) -> float:
    """Khe của câu một cụm khi lời Việt ước tính dài hơn khe: nới thêm tối đa max_s vào khoảng trống
    sau chỗ diễn viên dứt, dừng trước câu kế tiếp BORROW_GUARD_S (docs/adr/1025). Giọng Việt nói dư một chút
    sau khi diễn viên ngậm miệng tự nhiên hơn nhiều so với bị nén nhanh 1,3 lần. Không cần thì giữ target.
    Câu ở chỗ hai người nói chồng (talk_room_s, dubcore.core.crosstalk, docs/adr/1039) được nói dư cả khi
    đè lên
    câu của người khác; ước lượng nhân CROSSTALK_SLACK vì các câu chen ngắn thường đọc dài hơn ước lượng."""
    talk = seg.get("talk_room_s")
    talk = float(talk) if isinstance(talk, (int, float)) and not isinstance(talk, bool) else 0.0
    if talk > 0:
        estimate_s *= CROSSTALK_SLACK
    if estimate_s <= target + 0.01 or (max_s <= 0 and talk <= 0):
        return target
    _onset, offset = segment_speech_window(seg)
    me, start = int(seg["id"]), float(seg["start"])
    nxt = min((float(s["start"]) for s in segments
               if int(s["id"]) != me and float(s["start"]) > start + 1e-6), default=None)
    room = max(talk, max_s if nxt is None else min(max_s, nxt - offset - BORROW_GUARD_S))
    if room <= 0.01:
        return target
    return round(min(float(estimate_s), float(target) + room), 2)


def line_target(synth: Synth, seg: Mapping[str, Any],
                segments: Sequence[Mapping[str, Any]]) -> tuple[list[str] | None, float]:
    """(đoạn Việt của câu nói theo cụm hoặc None, khe TTS): câu nói theo cụm lấy khe của phrased; câu một cụm
    lấy cửa sổ nói, nới vào khoảng trống sau khi lời Việt ước tính dài hơn (borrowed_target,
    docs/adr/1025)."""
    parts, _found, phrase_target = phrased(seg)
    if phrase_target is not None:
        return parts, phrase_target
    target = slot_seconds(seg)
    est = estimate_speech_seconds(str(seg.get("vi") or ""), synth.policy.sec_per_syllable,
                                  normalize=normalize_vi) + UTTERANCE_OVERHEAD_S
    return None, borrowed_target(seg, target, est, segments, getattr(synth, "borrow_max_s", BORROW_MAX_S))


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


def _stash(take: _Take, out: Path, number: int) -> None:
    """Cất file của một lần sinh vào tts/tmp/{idx}.take{n}.wav trước khi sinh lần sau vào tts/{idx}.wav."""
    if take.path != out or not out.is_file():
        return
    dst = out.parent / "tmp" / f"{out.stem}.take{number}.wav"
    dst.parent.mkdir(parents=True, exist_ok=True)
    out.replace(dst)
    take.path = dst


def _take(synth: Synth, line: _Line) -> _Take:
    """Sinh thêm một lần cho câu vào tts/{idx}.wav (WAV mono 24 kHz). Lần sinh lại dùng seed khác và, xen kẽ,
    mẫu dự phòng (retake_plan); lần trước được cất vào tts/tmp."""
    assert synth.job_dir is not None
    idx = int(line.seg["id"])
    out = synth.job_dir / jobfile.tts_rel(idx)
    out.parent.mkdir(parents=True, exist_ok=True)
    text = normalize_vi(line.text)
    if not _WORD.search(text):
        raise StageError("TTS_FAILED", f"Câu {line.sid} không có chữ nào để đọc",
                         {"adapter_code": "EMPTY_TEXT", "segment_id": line.sid})
    attempt = len(line.takes) + 1
    if line.takes:
        _stash(line.takes[-1], out, attempt - 1)
    choice = line.choice
    seed, fallback = retake_plan(line.seed, attempt, choice.speaker_ref is not None)
    ref = choice.speaker_ref if fallback else choice.ref
    extra: dict[str, Any] = {}
    if choice.speaker_ref is not None and not fallback:
        extra[RETRY_REF_KEY] = choice.speaker_ref
    changes = retake_changes(synth.verifier.cfg, attempt)
    emo = choice.emotion
    alpha: float | None = None
    if emo is not None and emo.path is not None:
        alpha = float(emo.alpha)
        if "emotion_alpha" in changes:     # lần sinh lại theo cảm xúc câu gốc nhẹ hơn (docs/adr/1027)
            alpha = min(alpha, changes["emotion_alpha"])
        if alpha > 0.0:
            extra[EMOTION_REF_KEY] = str(emo.path)
            extra[EMOTION_ALPHA_KEY] = alpha
    if "temperature" in changes:
        extra[GENERATION_KEY] = {"temperature": changes["temperature"]}
    req = TTSRequest(text=text, out_path=out, lang="vi", ref=ref, seed=seed, extra=extra)
    res = synth.ctrl.synthesize(req, line.target, duration_mode=line.mode, duration_factor=line.factor)
    if Path(res.wav_path) != out:
        Path(res.wav_path).replace(out)
        res.wav_path = out
    ensure_wav_format(out, OUTPUT_SR, 1)
    if fallback:
        res.meta["retry_ref_used"] = True   # meta.ref_file của seg.tts theo mẫu dự phòng
    take = _Take(res=res, seed=seed, fallback_ref=fallback, path=out, changes=changes, emotion_alpha=alpha)
    line.takes.append(take)
    return take


def _block(synth: Synth, line: _Line, take: _Take) -> dict[str, Any]:
    """Khối seg.tts của lần sinh được giữ (mục Giao diện nội bộ, dubcore.tts.run); seed, hash theo lần đó."""
    seg, choice, target, res = line.seg, line.choice, line.target, take.res
    idx = int(seg["id"])
    duration_mode, seed, duration_factor = line.mode, take.seed, line.factor
    hash_value = _hash_for(synth, seg, choice, target, duration_mode, seed, line.text)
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
    if choice.emotion is not None:
        block["emotion"] = choice.emotion.info()
        if take.changes and "alpha" in block["emotion"] and take.emotion_alpha is not None:
            block["emotion"]["alpha"] = round(take.emotion_alpha, 4)   # alpha thật của lần sinh lại được giữ
    if take.changes:
        block["retake"] = dict(take.changes)
    meta = _meta(res.meta)
    ref_meta = choice.extra.get("speaker_cond" if meta.get("retry_ref_used") else "cond")
    if isinstance(ref_meta, Mapping):
        meta.update(ref_meta)
    elif choice.ref is not None:
        meta["ref_file"] = choice.hash_path
    if meta:
        block["meta"] = meta
    return block


def _finish(synth: Synth, line: _Line) -> dict[str, Any]:
    """Chọn lần sinh được giữ (verify.best_index), đưa file của nó về tts/{idx}.wav, xoá các lần còn lại, trả
    khối seg.tts kèm verify (nếu lần đó đã được chấm) và cập nhật số đo nghe lại."""
    assert synth.job_dir is not None
    takes = line.takes
    out = synth.job_dir / jobfile.tts_rel(int(line.seg["id"]))
    by_syllable = synth.verifier.cfg.max_syllable_error_rate is not None
    kept_i = best_index([t.check.cer if t.check is not None else None for t in takes],
                        [bool(t.res.meta.get("too_long")) for t in takes],
                        [float(t.res.meta.get("fit_error") or 0.0) for t in takes],
                        [t.check.syllable_errors if t.check is not None else None for t in takes]
                        if by_syllable else None)
    kept = takes[kept_i]
    if kept.path != out:
        kept.path.replace(out)
        kept.path = out
    for t in takes:
        if t is not kept and t.path != out:
            t.path.unlink(missing_ok=True)
    block = _block(synth, line, kept)
    if line.parts and line.found:
        # câu nói theo cụm: cắt file thành mảnh ứng với từng cụm gốc để khâu mix đặt (docs/adr/1016)
        try:
            cut = pieces_block(out, line.parts, line.found)
            if cut.get("pieces"):
                block.update(cut)
            else:   # TTS không ngừng ở ranh giới nào: đọc và đặt cả câu (docs/adr/1026)
                block["split_mode"] = cut.get("split_mode", "none")
        except Exception as e:   # cắt lỗi thì đặt cả câu như trước
            log.warning("câu %s: không cắt được mảnh theo cụm (%s), đặt cả câu", line.sid, e)
    v = synth.verifier
    verify = verify_block(v, [t.check for t in takes], [t.seed for t in takes],
                          [t.fallback_ref for t in takes], kept_i, [t.changes for t in takes])
    if verify is not None:
        block["verify"] = verify
        v.stats.lines += 1
        v.stats.cer_sum += float(verify["cer"])
        v.stats.syllable_errors += int(verify.get("syllable_errors") or 0)
        v.stats.syllables += int(verify.get("syllables") or 0)
        v.stats.mismatched += int(not verify["ok"])
    if len(takes) > 1:
        v.stats.regenerated += 1
        v.stats.retakes += len(takes) - 1
    return block


def _patch(line: _Line, block: Mapping[str, Any]) -> dict[str, Any]:
    """Patch job.json của một câu đã sinh: seg.tts, tts_stale, flags.too_long và flags.voice_mismatch (luôn
    ghi để xoá cờ của audio cũ; câu không được chấm thì false)."""
    verify = block.get("verify")
    mismatch = isinstance(verify, Mapping) and verify.get("ok") is False
    return {"tts": dict(block), "tts_stale": False,
            "flags": {"too_long": _too_long_flag(line.seg, block), "voice_mismatch": bool(mismatch)}}


def _settle(synth: Synth, lines: Sequence[_Line], *, retakes: bool = True,
            on_retake: Callable[[int], None] | None = None,
            ) -> tuple[dict[str, dict[str, Any]], BaseException | None]:
    """Nghe lại một nhóm câu vừa sinh (mỗi câu đã có lần đầu): chấm theo lô, sinh lại câu chưa khớp lời tới
    tổng max_attempts lần (retakes=False: chỉ chấm), rồi chốt từng câu. Trả (patch theo segment id, lỗi hết
    VRAM khi sinh lại để báo SAU khi đã ghi các câu). Lỗi khác ở lần sinh lại chỉ cảnh báo, giữ các lần đã
    có."""
    v = synth.verifier
    deferred: BaseException | None = None
    pending = [ln for ln in lines if ln.takes]
    while pending and v.active:
        checks = v.check([(ln.takes[-1].path, str(ln.seg.get("vi") or "")) for ln in pending])
        if checks is None:
            break
        for ln, c in zip(pending, checks):
            ln.takes[-1].check = c
        pending = [ln for ln in pending
                   if _failed(v, ln.takes[-1].check) and len(ln.takes) < v.cfg.max_attempts]
        if not retakes or not pending:
            break
        if on_retake is not None:
            on_retake(len(pending))
        t0 = time.monotonic()
        again: list[_Line] = []
        for ln in pending:
            try:
                _take(synth, ln)
                again.append(ln)
            except Exception as e:
                if is_oom(e):
                    deferred = e
                    break
                log.warning("câu %s: sinh lại sau khi nghe lại lỗi, giữ lần trước: %s", ln.sid, e)
            finally:
                _after_line()
        v.stats.regen_s += time.monotonic() - t0
        if deferred is not None:
            break
        pending = again
    return {ln.sid: _patch(ln, _finish(synth, ln)) for ln in lines if ln.takes}, deferred


def _failed(verifier: Verifier, check: Check | None) -> bool:
    """Lần sinh đã chấm mà nên sinh lại (Verifier.needs_retake)."""
    return check is not None and verifier.needs_retake(check)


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
    choice = _conditioned_choice(synth, choice, speakers, job or {}, overlap_ids)
    return _with_emotion(synth, choice, seg, overlap_ids, job or {}, source_lang)


def _emotion_plan(synth: Synth, job: Mapping[str, Any], overlap_ids: set[int] | None) -> _EmotionPlan:
    """Biên câu bên cạnh và (khi bật adaptive hay intense_ref) độ mạnh mọi câu, tính một lần cho cả lượt chạy
    (độ mạnh cache ở refs/emo/intensity.json). Lỗi đo độ mạnh chỉ cảnh báo."""
    if synth.emo_plan is None:
        assert synth.job_dir is not None
        segments = [s for s in job.get("segments") or [] if isinstance(s, Mapping)]
        ids = overlap_ids if overlap_ids is not None else overlapping_ids(segments)
        ids = ids | synth.mixed_ids
        z: dict[int, float] = {}
        below: dict[int, float] = {}
        if synth.emotion.adaptive or synth.emotion.intense_ref or synth.emotion.soft_ref:
            try:
                z = job_intensity(synth.job_dir, segments, ids)
                if synth.emotion.soft_ref:
                    below = quieter_than_ref(measure_lines(synth.job_dir, segments, ids), segments,
                                             job.get("speakers") or {})
            except Exception as e:
                if is_oom(e):
                    raise
                log.warning("không đo được độ mạnh các câu, dùng alpha cố định và mẫu giọng thường: %s", e)
        synth.emo_plan = _EmotionPlan(z=z, bounds=neighbor_bounds(segments), below=below)
    return synth.emo_plan


def _intense_for(synth: Synth, plan: _EmotionPlan, label: str, job: Mapping[str, Any],
                 overlap_ids: set[int] | None, source_lang: str, soft: bool = False) -> IntenseRef | None:
    """Mẫu giọng mạnh (hoặc mẫu giọng nhỏ khi soft) của nhân vật, dựng một lần mỗi lượt chạy."""
    cache = plan.soft if soft else plan.intense
    if label not in cache:
        assert synth.job_dir is not None
        segments = [s for s in job.get("segments") or [] if isinstance(s, Mapping)]
        ids = (overlap_ids if overlap_ids is not None else overlapping_ids(segments)) | synth.mixed_ids
        build, measure = (build_soft_ref, plan.below) if soft else (build_intense_ref, plan.z)
        try:
            cache[label] = build(synth.job_dir, label, segments, measure, synth.emotion, synth.ref_cond, ids,
                                 ref_lang=source_lang)
        except Exception as e:
            if is_oom(e):
                raise
            log.warning("nhân vật %s: không dựng được mẫu giọng %s, dùng mẫu thường: %s", label,
                        "nhỏ" if soft else "mạnh", e)
            cache[label] = None
    return cache[label]


def _with_emotion(synth: Synth, choice: RefChoice, seg: Mapping[str, Any], overlap_ids: set[int] | None,
                  job: Mapping[str, Any], source_lang: str) -> RefChoice:
    """Gắn mẫu cảm xúc theo câu (docs/adr/1020) khi bật và adapter nhận. Câu đã lấy chính đoạn gốc làm mẫu
    giọng (clone_per_line) thì cảm xúc đã theo câu, không cần mẫu riêng. Với độ mạnh của câu (docs/adr/1022):
    câu mạnh của nhân vật voice_mode clone dùng mẫu giọng mạnh (mẫu thường thành mẫu dự phòng khi sinh lại),
    alpha theo độ lệch giữa câu và mẫu được ghép. Lỗi cắt mẫu chỉ cảnh báo."""
    pol = synth.emotion
    if not pol.enabled or not synth.adapter.capabilities.emotion_ref or choice.ref is None \
            or synth.job_dir is None or (choice.info or {}).get("source") == "line":
        return choice
    idx = int(seg["id"])
    plan = _emotion_plan(synth, job, overlap_ids)
    z = plan.z.get(idx)
    z_ref = 0.0
    intense = soft = False
    clone = choice.voice_mode == "clone" and bool(choice.label)
    want_soft = pol.soft_ref and clone and plan.below.get(idx, 0.0) >= pol.soft_db
    if want_soft or (pol.intense_ref and z is not None and z >= pol.intense_z and clone):
        ir = _intense_for(synth, plan, str(choice.label), job, overlap_ids, source_lang, soft=want_soft)
        if ir is not None:
            extra = dict(choice.extra)
            extra["speaker_cond"] = extra.get("cond") or {"ref_file": choice.hash_path}
            extra["cond"] = ir.meta()
            choice = replace(choice, ref=ir.ref, hash_path=ir.rel, digest=ir.digest, extra=extra,
                             speaker_ref=choice.ref)
            soft, intense = want_soft, not want_soft
            z_ref = 0.0 if soft else ir.center
    try:
        emo = emotion_ref(synth.job_dir, seg, pol, overlap=segment_overlaps(seg, overlap_ids),
                          alpha=pol.line_alpha(z, z_ref), bounds=plan.bounds.get(idx))
    except Exception as e:
        if is_oom(e):
            raise
        log.warning("câu %s: không cắt được mẫu cảm xúc, dùng cảm xúc của mẫu giọng: %s",
                    jobfile.seg_id(idx), e)
        return choice
    return replace(choice, emotion=replace(emo, intensity=z, intense_ref=intense, soft_ref=soft))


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
                                            else overlapping_ids(segments)) | synth.mixed_ids,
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
    if speaker_ref is None and augment:   # mẫu nhân vật quá ngắn: lần sinh lại thử bản lặp hai lần (ADR 1039)
        speaker_ref = looped_ref(cond, synth.ref_cond)
        if speaker_ref is not None:
            extra["speaker_cond"] = {**cond.meta(job_dir), "ref_looped": True,
                                     "ref_file": jobfile.rel_path(job_dir, Path(speaker_ref.wav_path))}
    return RefChoice(ref=cond.ref, voice_mode=choice.voice_mode, hash_path=choice.hash_path,
                     digest=file_digest(cond.path), info=choice.info, extra=extra, speaker_ref=speaker_ref,
                     label=choice.label, voice_id=choice.voice_id)


def _hash_for(synth: Synth, seg: Mapping[str, Any], choice: RefChoice, target: float, mode: int,
              seed: int | None, text: str | None = None) -> str:
    """Hash của lần sinh; text là lời thật đưa cho TTS (câu nói theo cụm có dấu phẩy ở ranh giới cụm)."""
    return tts_hash(vi=str(seg.get("vi") or "") if text is None else text, voice_mode=choice.voice_mode,
                    ref_path=choice.hash_path,
                    ref_digest=choice.digest, target_duration=target, duration_mode=mode,
                    adapter=synth.preset, checkpoint=synth.checkpoint, seed=seed,
                    emotion=choice.emotion.hash_part() if choice.emotion is not None else None)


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
    synth.mixed_ids = crosstalk_ids(all_segments, overlap_spans(job))
    annotate_rooms(job)
    todo: list[tuple[dict[str, Any], RefChoice, float]] = []
    for seg in with_vi:
        choice = _choice_for(synth, seg, speakers, source_lang, overlap_ids, job)
        parts, target = line_target(synth, seg, all_segments)
        prev = seg.get("tts") if isinstance(seg.get("tts"), Mapping) else None
        prev_seed = _int_or_none(prev.get("seed")) if prev else None
        # Hạt giống "dính" theo câu: câu đã có giọng (kể cả do synthesize chọn seed khác) được so hash bằng
        # seed của chính nó, nên "Tạo lại video" không thay mất bản người dùng đã chọn (docs/adr/0175).
        check_seed = prev_seed if prev is not None and prev_seed is not None else synth.stage_seed
        expected = _hash_for(synth, seg, choice, target, synth.duration_mode, check_seed,
                             tts_text(parts) if parts else None)
        audio_rel = prev.get("audio") if prev is not None else None
        audio_ok = isinstance(audio_rel, str) and _audio_exists(job_dir, audio_rel)
        fresh = (prev is not None and not seg.get("tts_stale") and prev.get("hash") == expected and audio_ok)
        if fresh and prev is not None and (only_stale or _int_or_none(prev.get("run_no")) == synth.run_no):
            continue
        todo.append((seg, choice, target))   # hash mới (seed của khâu) ghi khi chốt câu (_block)
    total = len(todo)
    log.info("tts: %d câu có lời Việt, sinh %d (only_stale=%s, run_no=%d, adapter %s, mức %d)",
             len(with_vi), total, only_stale, synth.run_no, synth.preset, synth.duration_mode)
    if not total:
        progress(1.0, "Không có câu nào cần sinh lại")
        return
    # cùng nhân vật thì gom theo file mẫu giọng (mẫu thường, mẫu mạnh) để adapter ít tính lại điều kiện giọng
    def order(t: tuple[dict[str, Any], RefChoice, float]) -> tuple[Any, ...]:
        key = _voice_order(t[0], speakers)
        return (*key[:4], t[1].hash_path, *key[4:])

    todo.sort(key=order)
    progress(0.0, f"Đã sinh 0/{total} câu")
    _load(synth)
    synth.verifier.load()
    done = 0

    def save(group: list[_Line], *, retakes: bool) -> None:
        """Nghe lại nhóm câu rồi ghi job.json một lần cho cả nhóm (mỗi 10 câu, docs/adr/0175)."""
        def note(n: int) -> None:
            progress(done / total, f"Nghe lại: sinh lại {n} câu đọc chưa khớp lời")

        patches, deferred = _settle(synth, group, retakes=retakes, on_retake=note)
        if patches:
            jobfile.update_segments(job_dir, patches)
        if deferred is not None:
            raise deferred
        if retakes and any(len(ln.takes) > 1 for ln in group):
            progress(done / total, f"Đã sinh {done}/{total} câu")

    try:
        for start in range(0, total, SAVE_EVERY):
            group: list[_Line] = []
            for seg, choice, target in todo[start:start + SAVE_EVERY]:
                parts, found, _t = phrased(seg)
                line = _Line(seg=seg, choice=choice, target=target, mode=synth.duration_mode,
                             seed=synth.stage_seed, parts=parts, found=found)
                try:
                    _take(synth, line)
                except Exception as e:
                    # câu đã sinh xong trong nhóm được giữ: chỉ chấm (không sinh lại) rồi ghi, sau đó báo lỗi
                    save(group, retakes=False)
                    err = _segment_error(e, line.sid)
                    if err is e:
                        raise
                    raise err from e
                group.append(line)
                done += 1
                progress(done / total, f"Đã sinh {done}/{total} câu")
                _after_line()
            save(group, retakes=True)
    finally:
        synth.verifier.unload()
        synth.adapter.unload()
        emit_metrics(**synth.verifier.metrics())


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
    synth.verifier.load()
    try:
        def one(sid: str) -> dict[str, Any]:
            current = jobfile.load(job_dir)
            synth.mixed_ids = crosstalk_ids(current.get("segments") or [], overlap_spans(current))
            annotate_rooms(current)
            seg = jobfile.find_segments(current, [sid])[0]
            if seg.get("keep_original") or not isinstance(seg.get("vi"), str) or not seg["vi"].strip():
                raise StageError("TTS_FAILED", f"Câu {sid} chưa có lời tiếng Việt",
                                 {"adapter_code": "NO_VI", "segment_id": sid})
            params = task_params.get(sid) or {}
            parts, found, _t = phrased(seg)
            target = params.get("target_duration")
            given = round(float(target), 2) if isinstance(target, (int, float)) and target > 0 else None
            target = given if given is not None and not seg.get("talk_room_s") \
                else max(given or 0.0, line_target(synth, seg, current.get("segments") or [])[1])
            mode = _duration_mode(params.get("duration_mode", synth.duration_mode))
            seed = _int_or_none(params.get("seed")) if "seed" in params else synth.stage_seed
            factor = params.get("duration_factor")
            factor = float(factor) if isinstance(factor, (int, float)) else None
            choice = _choice_for(synth, seg, current.get("speakers") or {}, source_lang_of(current, cfg),
                                 overlapping_ids(current.get("segments") or []), current)
            line = _Line(seg=seg, choice=choice, target=target, mode=mode, seed=seed, factor=factor,
                         parts=parts, found=found)
            try:
                _take(synth, line)
            finally:
                _after_line()
            patches, deferred = _settle(synth, [line])
            jobfile.update_segments(job_dir, patches)
            if deferred is not None:
                raise deferred
            patch = patches[sid]
            block = patch["tts"]
            out: dict[str, Any] = {
                "duration": block["duration"], "audio": block["audio"], "target_duration": target,
                "speed": block["speed"], "overflow_sec": block["overflow_sec"], "too_long": block["too_long"],
                "seed": block["seed"], "voice_mismatch": patch["flags"]["voice_mismatch"]}
            verify = block.get("verify")
            if isinstance(verify, Mapping):
                out["verify"] = {k: verify[k] for k in ("ok", "cer", "attempts") if k in verify}
            return out

        return run_segments("synthesize", segment_ids, one, progress, task_params,
                            message="Đã sinh {done}/{total} câu")
    finally:
        synth.verifier.unload()
        synth.adapter.unload()
        emit_metrics(**synth.verifier.metrics())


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
    "safe_path", "slot_seconds",
]
