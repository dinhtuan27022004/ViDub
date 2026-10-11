"""Khâu separate: tách audio/source_44k.wav thành stems/vocals.wav (giọng nói) và stems/bgm.wav (nhạc nền
cùng mọi âm thanh còn lại), cả hai 44,1 kHz stereo.

    run(job_dir, cfg, progress)    điểm vào của dubcore.run (dubcore.core.stage_api)

Adapter tạo bằng dubcore.core.registry.create_from_config("separate", cfg["stages"]["separate"]) (demucs ở
venv demucs; profile dev dùng mock). Adapter ghi file ở đâu thì khâu cũng đưa về đúng hai tên chuẩn, đúng
44,1 kHz stereo và dài đúng bằng audio vào. job.json thêm "vocals": "stems/vocals.wav" và
"background": "stems/bgm.wav". Khâu luôn chạy vì mix luôn cần stem bgm.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any, Mapping

from dubcore.core import jobfile, registry
from dubcore.core.audio_utils import audio_info, resample_wav
from dubcore.core.ffmpeg import run_ffmpeg
from dubcore.core.interfaces import ProgressFn, Stage, StageError

log = logging.getLogger(__name__)

STEM_SR = 44_100
STEM_CHANNELS = 2


def fit_stem(src: Path, dst: Path, frames: int, sr: int = STEM_SR, channels: int = STEM_CHANNELS) -> Path:
    """Đưa stem về đúng sr, số kênh và đúng `frames` mẫu (đệm lặng hoặc cắt đuôi), ghi nguyên tử vào dst.

    File đã đúng hết thì chỉ đổi tên (src khác dst) hoặc để nguyên."""
    info = audio_info(src)
    if info.samplerate == sr and info.channels == channels and info.frames == frames and info.format == "WAV":
        if src.resolve() != dst.resolve():
            os.replace(src, dst)
        return dst
    if frames <= 0:
        raise StageError("STAGE_FAILED", f"audio vào rỗng, không đưa được {src.name} về độ dài 0")
    tmp = dst.with_name(dst.name + ".fit.part")
    try:
        if info.samplerate != sr or info.channels != channels or info.format != "WAV":
            resample_wav(src, tmp, sr, channels)
            work = tmp
        else:
            work = src
        out = dst.with_name(dst.name + ".part")
        codec = "pcm_f32le" if info.subtype == "FLOAT" else "pcm_s16le"
        try:
            run_ffmpeg(["-i", str(work), "-af", f"apad=whole_len={frames},atrim=end_sample={frames}",
                        "-ar", str(sr), "-ac", str(channels), "-c:a", codec, "-f", "wav", str(out)])
            os.replace(out, dst)
        finally:
            out.unlink(missing_ok=True)
    finally:
        tmp.unlink(missing_ok=True)
    if src.exists() and src.resolve() != dst.resolve():
        src.unlink()
    return dst


def _remove_empty_dirs(directory: Path, stop: Path) -> None:
    """Xoá các thư mục rỗng adapter để lại dưới stems/ (ví dụ stems/htdemucs/source_44k/ của Demucs)."""
    directory, stop = directory.resolve(), stop.resolve()
    while directory != stop and stop in directory.parents:
        try:
            directory.rmdir()
        except OSError:   # còn file hoặc không xoá được: dừng
            return
        directory = directory.parent


def _input_audio(job_dir: Path, job: Mapping[str, Any]) -> Path:
    rel = (job.get("audio") or {}).get("source_44k") or jobfile.AUDIO_44K
    path = jobfile.abs_path(job_dir, rel)
    if not path.is_file():
        raise StageError("STAGE_FAILED", f"Chưa có {rel}: cần chạy khâu lấy âm thanh (extract) trước",
                         {"missing": str(rel)})
    return path


def run(job_dir: Path, cfg: dict[str, Any], progress: ProgressFn) -> None:
    """Điểm vào của khâu separate (dubcore.run separate --job-dir ...)."""
    job_dir = Path(job_dir)
    job = jobfile.load(job_dir)
    audio = _input_audio(job_dir, job)
    info = audio_info(audio)
    frames = int(round(info.frames * STEM_SR / info.samplerate))   # độ dài stem tính theo 44,1 kHz
    stems = job_dir / "stems"
    stems.mkdir(parents=True, exist_ok=True)
    st = cfg["stages"][Stage.SEPARATE.value]
    sep = registry.create_from_config(Stage.SEPARATE, st)
    progress(0.0, "Đang tách lời khỏi nhạc nền")
    sep.load()
    try:
        res = sep.separate(audio, stems, progress)  # type: ignore[attr-defined]
    finally:
        sep.unload()
    vocals = jobfile.abs_path(job_dir, jobfile.VOCALS)
    bgm = jobfile.abs_path(job_dir, jobfile.BACKGROUND)
    for got, want, name in ((Path(res.vocals), vocals, "vocals"), (Path(res.background), bgm, "bgm")):
        if not got.is_file():
            raise StageError("STAGE_FAILED", f"adapter {st.get('adapter')} không ghi stem {name}",
                             {"missing": str(got)})
        fit_stem(got, want, frames)
        _remove_empty_dirs(got.parent, stems)
    with jobfile.edit(job_dir) as job:
        job["vocals"] = jobfile.VOCALS
        job["background"] = jobfile.BACKGROUND
    log.info("separate: %s, %s (%d mẫu, %d Hz stereo)", jobfile.VOCALS, jobfile.BACKGROUND, frames, STEM_SR)
    progress(1.0, "Đã tách lời khỏi nhạc nền")


__all__ = ["STEM_CHANNELS", "STEM_SR", "fit_stem", "run"]
