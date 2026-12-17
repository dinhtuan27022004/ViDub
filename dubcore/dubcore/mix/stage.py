"""Khâu mix: trộn giọng Việt với nhạc nền, chuẩn hoá độ to, ghép vào video.

    run(job_dir, cfg, progress)    điểm vào của dubcore.run (dubcore.core.stage_api: "dubcore.mix", "run")

Đầu vào (mục Giao diện nội bộ): job.json (video, background, segments[].tts, speakers), cfg["options"]["mix"]
{ducking_db, max_atempo, burn_subtitles}, cfg["stages"]["mix"] (ffmpeg_mix, params loudnorm_i -16;
level_match,
loudness_target, tone của khối khâu, docs/adr/1015, 1018),
cfg["run"]["run_no"]. Tạo adapter bằng registry rồi gọi mix_and_render. Ghi vào job.json:
- outputs {run_no, tts_adapter, video, video_subtitled, preview, dubbed_audio, loudness_lufs, applied_speed,
  overflow}; preview là bản xem trước 480p cho trình phát web (output/r{n}/preview.mp4,
  stages.mix.params.preview), video_subtitled là video có phụ đề Việt trong hình để chọn lúc tải về
  (output/r{n}/dubbed_subtitled.mp4, stages.mix.subtitled_copy, docs/adr/1037), cả hai chỉ ghi khi có;
  tts_adapter là adapter ghi ở segments[].tts.adapter (mọi câu của một lần mix cùng một adapter vì adapter
  nằm trong hash).
- outputs.original_voice {spans: [{start, end}], segment_ids, sounds}: các khoảng trên timeline phát lại giọng
  gốc (stems/vocals.wav) và id các câu chưa có giọng Việt (không keep_original) được phát giọng gốc thay vì để
  lặng (docs/adr/1013); stages.mix.original_fallback: false thì chỉ câu keep_original. sounds là phần tiếng
  không lời giữa các câu (tiếng thở dài, tiếng thở; stages.mix.vocal_sounds, docs/adr/1023), đã gộp vào spans.
- mỗi câu đã trộn: tts.speed = tts.mix_atempo = tts.meta.atempo = atempo thực dùng (ba chỗ mà API, code khung
  và bộ metric lần lượt đọc), tts.overflow_sec = phần còn dài hơn khe; còn dài hơn khe quá dung sai của lớp
  thời lượng (tolerance × khe, mặc định 5 %) thì flags.too_long để khâu dịch rút gọn.
Ngân sách tăng tốc chung và dung sai lấy từ stages.tts.duration của cấu hình (mặc định 1,3 và 0,05), để
khâu tts và mix dùng cùng số; options.mix.max_atempo chỉ siết thêm.
"""

from __future__ import annotations

import logging
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from dubcore.core import jobfile, registry
from dubcore.core.config import load_config
from dubcore.core.interfaces import Mixer, ProgressFn, Stage
from dubcore.mix.plan import DEFAULT_BUDGET
from dubcore.mix.render import mix_and_render

log = logging.getLogger(__name__)

DEFAULT_TOLERANCE = 0.05     # tts.duration.tolerance mặc định (dubcore.tts.duration.DurationPolicy)


@dataclass(frozen=True)
class DurationRules:
    max_total_speedup: float = DEFAULT_BUDGET   # ngân sách tăng tốc chung tts + mix
    tolerance: float = DEFAULT_TOLERANCE        # câu dài hơn khe quá tolerance × khe thì too_long


def duration_rules(cfg: Mapping[str, Any]) -> DurationRules:
    """Ngân sách và dung sai cho mix: stages.mix.max_total_speedup / too_long_tolerance nếu có, không thì
    stages.tts.duration của cấu hình (theo profile); không đọc được thì 1,3 và 0,05."""
    st = (cfg.get("stages") or {}).get(Stage.MIX.value) or {}
    budget, tolerance = st.get("max_total_speedup"), st.get("too_long_tolerance")
    path = cfg.get("config_path")
    if (budget is None or tolerance is None) and path:
        try:
            config = load_config(path)
            duration = registry.resolve_stage(config, Stage.TTS, str(cfg.get("profile") or "gpu12")).get(
                "duration") or {}
            budget = duration.get("max_total_speedup") if budget is None else budget
            tolerance = duration.get("tolerance") if tolerance is None else tolerance
        except Exception as e:   # cấu hình hỏng không chặn khâu mix: dùng số canon
            log.warning("không đọc được stages.tts.duration từ %s (%s), dùng ngân sách %.1f", path, e,
                        DEFAULT_BUDGET)
    return DurationRules(max(1.0, float(budget if budget is not None else DEFAULT_BUDGET)),
                         max(0.0, float(tolerance if tolerance is not None else DEFAULT_TOLERANCE)))


def speedup_budget(cfg: Mapping[str, Any]) -> float:
    """max_total_speedup cho mix (xem duration_rules)."""
    return duration_rules(cfg).max_total_speedup


def _tts_adapter(segments: list[dict[str, Any]], applied: Mapping[str, float], fallback: str | None) -> str:
    counts = Counter(str(s["tts"]["adapter"]) for s in segments
                     if str(s.get("id")) in applied and isinstance(s.get("tts"), Mapping)
                     and s["tts"].get("adapter"))
    if len(counts) > 1:
        log.warning("các câu dùng nhiều adapter TTS khác nhau: %s", dict(counts))
    if counts:
        return counts.most_common(1)[0][0]
    return fallback or "unknown"


def run(job_dir: Path, cfg: dict[str, Any], progress: ProgressFn) -> None:
    """Điểm vào của khâu mix (dubcore.run mix --job-dir ...)."""
    job_dir = Path(job_dir)
    job = jobfile.load(job_dir)
    options = cfg.get("options") or {}
    mix_opts = options.get("mix") or {}
    run_no = int((cfg.get("run") or {}).get("run_no") or job.get("run_no") or 1)
    st = cfg["stages"][Stage.MIX.value]
    params = st.get("params") or {}
    mixer: Mixer = registry.create_from_config(Stage.MIX, st)  # type: ignore[assignment]
    rules = duration_rules(cfg)
    result = mix_and_render(
        mixer, job, job_dir, run_no,
        ducking_db=float(mix_opts.get("ducking_db", -12.0)),
        max_atempo=float(mix_opts.get("max_atempo", 1.3)),
        max_total_speedup=rules.max_total_speedup,
        loudness_lufs=float(params.get("loudnorm_i", -16.0)),
        burn_subtitles=bool(mix_opts.get("burn_subtitles", False)),
        progress=progress,
        original_fallback=bool(st.get("original_fallback", True)),
        level_match=st.get("level_match"),
        loudness_target=str(st.get("loudness_target") or "fixed"),
        tone=st.get("tone"),
        vocal_sounds=st.get("vocal_sounds"),
        pieces=st.get("pieces"),
        subtitled_copy=bool(st.get("subtitled_copy", True)))
    applied: dict[str, float] = result["applied_speed"]
    timing: dict[str, dict[str, float]] = result.get("timing") or {}
    overflow = {int(o["id"]): float(o["overflow_sec"]) for o in result["overflow"]}
    with jobfile.edit(job_dir) as job:
        segments = [s for s in job.get("segments") or [] if isinstance(s, dict)]
        for seg in segments:
            key = str(seg.get("id"))
            tts = seg.get("tts")
            if key not in applied or not isinstance(tts, dict):
                continue
            atempo = applied[key]
            tts["speed"] = atempo
            tts["mix_atempo"] = atempo
            meta = tts.get("meta") if isinstance(tts.get("meta"), dict) else {}
            meta["atempo"] = atempo
            tts["meta"] = meta
            over = overflow.get(int(seg["id"]), 0.0)
            tts["overflow_sec"] = over
            # Chỗ đặt giọng Việt và độ lệch chỗ dứt so với câu gốc (docs/adr/1008); mức đã cộng theo giọng gốc
            # (mix_gain_db, docs/adr/1015); chỗ đặt từng mảnh của câu nói theo cụm (docs/adr/1016).
            placed = dict(timing.get(key) or {})
            pieces_placed = placed.pop("pieces_placed", None)
            tts.update(placed)
            if isinstance(pieces_placed, list) and isinstance(tts.get("pieces"), list) \
                    and len(pieces_placed) == len(tts["pieces"]):
                for piece, where in zip(tts["pieces"], pieces_placed):
                    if isinstance(piece, dict):
                        piece.update(where)
            target = tts.get("target_duration") or float(seg["end"]) - float(seg["start"])
            if over > rules.tolerance * float(target):
                jobfile.set_flag(seg, "too_long", True)
        outputs: dict[str, Any] = {
            "run_no": result["run_no"],
            "tts_adapter": _tts_adapter(segments, applied, (options.get("tts") or {}).get("adapter")),
            "video": result["video"],
            "dubbed_audio": result["dubbed_audio"],
            "applied_speed": applied,
            "overflow": result["overflow"],
        }
        if result.get("preview"):
            outputs["preview"] = result["preview"]
        if result.get("video_subtitled"):
            outputs["video_subtitled"] = result["video_subtitled"]
        if result.get("loudness_lufs") is not None:
            outputs["loudness_lufs"] = result["loudness_lufs"]
        # Độ to đích, mức hạ nhạc nền thực dùng và độ lọt giọng gốc trong nhạc nền (docs/adr/1015).
        for k in ("loudness_target", "ducking_db", "bleed"):
            if result.get(k) is not None:
                outputs[k] = result[k]
        # Chỗ phát lại giọng gốc thay vì để lặng (câu keep_original, câu chưa có giọng Việt, đoạn có tiếng
        # chưa có câu; docs/adr/1013; tiếng không lời giữa các câu, docs/adr/1023).
        outputs["original_voice"] = result.get("original_voice") or {"spans": [], "segment_ids": []}
        job["outputs"] = outputs
    orig = result.get("original_voice") or {}
    log.info("mix: lượt %d, %d câu, %d câu tràn khe, %s LUFS, giọng gốc %d khoảng (%d câu chưa có giọng "
             "Việt)", run_no, len(applied), len(overflow), result.get("loudness_lufs"),
             len(orig.get("spans") or []), len(orig.get("segment_ids") or []))


__all__ = ["DurationRules", "duration_rules", "run", "speedup_budget"]
