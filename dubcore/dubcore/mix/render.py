"""mix_and_render: dựng MixInput từ job.json rồi gọi adapter trộn (mục Giao diện nội bộ).

    mix_and_render(mixer, job, job_dir, run_no, ducking_db=-12.0, max_atempo=1.3, max_total_speedup=1.3,
                   loudness_lufs=-16.0, burn_subtitles=False, progress=None) -> dict

Mỗi câu có tts.audio thành một MixClip đặt tại start, khe là tts.target_duration (thiếu thì end - start),
pre_speedup là phần đã tăng tốc ở khâu tts (tts.total_speedup, thiếu thì tts.meta.total_speedup rồi
tts.pre_speed). Ngân sách đưa cho adapter là min(max_total_speedup, max_atempo), nên atempo của câu bằng
min(max_atempo, max_total_speedup / pre_speedup, max(1, duration / target_duration)). Kế hoạch từng câu
(dubcore.mix.plan) tính một lần ở đây và đưa kèm RenderInput để adapter dùng đúng cùng số. Kết quả ghi vào
output/r{run_no}/dubbed.mp4 (khi có hình) và output/r{run_no}/vi_audio.wav; file tạm ở mix/. Hàm không ghi
job.json: khâu mix (dubcore.mix.stage) ghi outputs và cập nhật tts của từng câu.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from dubcore.audio.probe import probe_media
from dubcore.core import jobfile
from dubcore.core.interfaces import MixClip, Mixer, MixInput, ProgressFn, StageError
from dubcore.core.progress import null_progress, scaled
from dubcore.mix.loudness import measure_loudness
from dubcore.mix.plan import ClipPlan, plan_clips
from dubcore.mix.subtitles import render_subtitles

log = logging.getLogger(__name__)

SUBTITLES_NAME = "subtitles.srt"


@dataclass
class RenderInput(MixInput):
    """MixInput kèm phần riêng của một job: thư mục file tạm (mix/), độ dài timeline và kế hoạch từng câu.

    Adapter đọc các trường này bằng getattr nên vẫn nhận MixInput thường (khi đó tự tính kế hoạch và dùng
    thư mục tạm cạnh out_audio)."""

    work_dir: Path | None = None
    duration: float | None = None
    plan: list[ClipPlan] | None = None


def _num(value: Any) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value)) \
            and float(value) > 0:
        return float(value)
    return None


def pre_speedup_of(tts: Mapping[str, Any]) -> float:
    """Phần tăng tốc đã dùng ở khâu tts: total_speedup (code khung), meta.total_speedup (bộ metric) hoặc
    pre_speed (mục Giao diện nội bộ); không có thì 1."""
    meta = tts.get("meta") if isinstance(tts.get("meta"), Mapping) else {}
    for value in (tts.get("total_speedup"), meta.get("total_speedup"), tts.get("pre_speed")):
        v = _num(value)
        if v is not None:
            return v
    return 1.0


def job_clips(job: Mapping[str, Any], job_dir: Path) -> tuple[list[MixClip], list[int]]:
    """MixClip của các câu đã có giọng (theo start), kèm id câu tương ứng. Thiếu file giọng thì lỗi."""
    clips: list[MixClip] = []
    ids: list[int] = []
    segments = [s for s in job.get("segments") or [] if isinstance(s, Mapping)]
    for seg in sorted(segments, key=lambda s: (float(s["start"]), int(s["id"]))):
        tts = seg.get("tts")
        if not isinstance(tts, Mapping) or not tts.get("audio"):
            continue
        path = jobfile.abs_path(job_dir, str(tts["audio"]))
        sid = int(seg["id"])
        if not path.is_file():
            raise StageError("STAGE_FAILED", f"Thiếu file giọng {tts['audio']} của câu {jobfile.seg_id(sid)}",
                             {"segment_id": jobfile.seg_id(sid), "missing": str(tts["audio"])})
        start, end = float(seg["start"]), float(seg["end"])
        target = _num(tts.get("target_duration")) or max(0.01, end - start)
        clips.append(MixClip(wav_path=path, start=start, target_duration=target,
                             pre_speedup=pre_speedup_of(tts)))
        ids.append(sid)
    return clips, ids


def _video_of(job: Mapping[str, Any], job_dir: Path) -> Path | None:
    rel = job.get("video")
    has_video = job.get("has_video")
    if not rel or has_video is False:
        return None
    path = jobfile.abs_path(job_dir, str(rel))
    if not path.is_file():
        if has_video:
            raise StageError("STAGE_FAILED", f"Không tìm thấy video gốc {rel}", {"missing": str(rel)})
        return None
    if has_video is None:
        return path if probe_media(path).has_video else None
    return path


def mix_and_render(mixer: Mixer, job: dict[str, Any], job_dir: Path, run_no: int, ducking_db: float = -12.0,
                   max_atempo: float = 1.3, max_total_speedup: float = 1.3, loudness_lufs: float = -16.0,
                   burn_subtitles: bool = False, progress: ProgressFn | None = None) -> dict[str, Any]:
    """Trộn giọng Việt của job với nhạc nền, ghép vào video; trả {run_no, video, dubbed_audio, loudness_lufs,
    applied_speed, overflow} (đường dẫn tương đối với thư mục job)."""
    prog = progress or null_progress
    job_dir = Path(job_dir)
    if int(run_no) < 1:
        raise StageError("STAGE_FAILED", f"run_no phải từ 1: {run_no}")
    bg_rel = str(job.get("background") or jobfile.BACKGROUND)
    background = jobfile.abs_path(job_dir, bg_rel)
    if not background.is_file():
        raise StageError("STAGE_FAILED",
                         f"Chưa có nhạc nền {bg_rel}: cần chạy khâu tách lời (separate) trước",
                         {"missing": bg_rel})
    video = _video_of(job, job_dir)
    clips, ids = job_clips(job, job_dir)
    if not clips:
        log.warning("job chưa có câu nào có giọng Việt: bản trộn chỉ có nhạc nền")
    budget = max(1.0, min(float(max_total_speedup), float(max_atempo)))
    top_db = float(getattr(mixer, "top_db", 40.0))
    plan = plan_clips(clips, budget, None, top_db)
    audio_rel = jobfile.output_rel(int(run_no), jobfile.OUTPUT_AUDIO)
    video_rel = jobfile.output_rel(int(run_no), jobfile.OUTPUT_VIDEO) if video is not None else None
    work = job_dir / jobfile.MIX_DIR
    work.mkdir(parents=True, exist_ok=True)
    subtitles: Path | None = None
    if burn_subtitles:
        if video is None:
            log.warning("burn_subtitles=true nhưng job không có hình: bỏ qua phụ đề")
        else:
            subtitles = work / SUBTITLES_NAME
            jobfile.atomic_write_text(subtitles, render_subtitles(job.get("segments") or [], "srt", "vi"))
    inp = RenderInput(background=background, clips=clips, out_audio=jobfile.abs_path(job_dir, audio_rel),
                      video=video, out_video=jobfile.abs_path(job_dir, video_rel) if video_rel else None,
                      ducking_db=float(ducking_db), max_total_speedup=budget, loudnorm_i=float(loudness_lufs),
                      subtitles=subtitles, work_dir=work, plan=plan)
    mixer.load()
    try:
        mixer.mix(inp, scaled(prog, 0.0, 0.96))
    finally:
        mixer.unload()
    loud = measure_loudness(inp.out_audio)
    applied = {str(sid): p.atempo for sid, p in zip(ids, plan)}
    overflow = [{"id": sid, "overflow_sec": round(p.overflow, 2)} for sid, p in zip(ids, plan)
                if not p.silent and round(p.overflow, 2) > 0]
    prog(1.0, "Đã xong video lồng tiếng")
    return {
        "run_no": int(run_no),
        "video": video_rel,
        "dubbed_audio": audio_rel,
        "loudness_lufs": round(loud.integrated, 1) if math.isfinite(loud.integrated) else None,
        "applied_speed": applied,
        "overflow": overflow,
    }


__all__ = ["RenderInput", "job_clips", "mix_and_render", "pre_speedup_of"]
