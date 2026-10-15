"""Dựng media tổng hợp cho test của khâu âm thanh (extract, separate, asr, diarize) và mix.

Không dùng audio có bản quyền: mọi tín hiệu tổng hợp bằng numpy, tất định theo seed; hình là nền màu của
ffmpeg (lavfi color). Dùng trong test: ``import media_builder as mb`` (thư mục tests/ nằm trên sys.path).

- speech_like: "giọng" là chuỗi hài của f0 (năng lượng chủ yếu trong 250-3800 Hz, dải lời của adapter mock
  separate), bao âm tiết 4 Hz không về 0, rung cao độ nhẹ; f0 140 Hz nghe như giọng nam, 220 Hz như giọng nữ.
- music_bed: bass 45-80 Hz cộng hi-hat lọc cao trên 6 kHz, nằm ngoài dải lời nên mock separate đưa vào bgm.
- dialogue: đặt các câu (Line) lên timeline stereo cùng nhạc nền; ground truth là danh sách Line.
- make_video / make_audio_only: đóng gói bằng ffmpeg (mp4/mov/mkv: h264 + aac; webm: vp8 + opus).
- tts_clip: file như đầu ra của DurationController (24 kHz mono PCM16, lặng 50 ms mỗi bên).
- new_job / build_stage_cfg: thư mục job tối thiểu và cfg giống dubcore.run dựng cho một khâu.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator, Mapping, Sequence

import numpy as np
import soundfile as sf

SR = 44_100
TTS_SR = 24_000
REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = REPO_ROOT / "configs" / "pipeline.yaml"
HAVE_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


def fast_tmpdir(fallback: Path, prefix: str = "dubcore-audio-") -> Iterator[Path]:
    """Thư mục tạm trên tmpfs (/dev/shm) nếu có, không thì dưới fallback; xoá khi xong (dùng với yield from).

    Ổ /data_hdd của máy dev thường bận: fsync của jobfile.save có thể mất vài trăm ms."""
    shm = Path("/dev/shm")
    if shm.is_dir() and os.access(shm, os.W_OK):
        path = Path(tempfile.mkdtemp(prefix=prefix, dir=shm))
    else:
        fallback.mkdir(parents=True, exist_ok=True)
        path = Path(tempfile.mkdtemp(prefix=prefix, dir=fallback))
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


@dataclass(frozen=True)
class Line:
    start: float
    duration: float
    f0: float = 140.0
    amp: float = 0.3
    speaker: str = "A"

    @property
    def end(self) -> float:
        return self.start + self.duration


# ---- tín hiệu ----

def speech_like(duration: float, sr: int = SR, f0: float = 140.0, amp: float = 0.3, seed: int = 0,
                syllable_hz: float = 4.0, harmonics: int = 24) -> np.ndarray:
    """Tín hiệu giống lời nói (mono float32): hài của f0 tới 4 kHz, bao âm tiết, rung cao độ 5 Hz."""
    n = int(round(duration * sr))
    if n <= 0:
        return np.zeros(0, np.float32)
    rng = np.random.default_rng(seed)
    t = np.arange(n) / sr
    vibrato = 1.0 + 0.01 * np.sin(2 * np.pi * 5.0 * t + rng.uniform(0, 2 * np.pi))
    phase = 2 * np.pi * np.cumsum(f0 * vibrato) / sr
    sig = np.zeros(n)
    for k in range(1, harmonics + 1):
        if f0 * k >= 4000:
            break
        sig += np.sin(k * phase + rng.uniform(0, 2 * np.pi)) / k ** 0.7
    env = 0.6 + 0.4 * np.sin(2 * np.pi * syllable_hz * t + rng.uniform(0, 2 * np.pi))
    ramp = np.minimum(1.0, np.minimum(t, t[::-1]) / 0.02)       # 20 ms vào/ra để không lách cách
    sig = sig * env * ramp
    peak = float(np.max(np.abs(sig))) or 1.0
    return (amp * sig / peak).astype(np.float32)


def music_bed(duration: float, sr: int = SR, amp: float = 0.05, seed: int = 0) -> np.ndarray:
    """Nhạc nền stereo (n, 2) float32: bass 45/80 Hz và hi-hat (nhiễu lọc cao) mỗi 0,25 giây."""
    n = int(round(duration * sr))
    rng = np.random.default_rng(seed)
    t = np.arange(n) / sr
    bass = np.sin(2 * np.pi * 45.0 * t) + 0.5 * np.sin(2 * np.pi * 80.0 * t + 0.3)
    noise = rng.standard_normal(n)
    hats = np.zeros(n)
    if n:
        spec = np.fft.rfft(noise)
        freqs = np.fft.rfftfreq(n, 1 / sr)
        spec[freqs < 6000] = 0
        high = np.fft.irfft(spec, n)
        beat = (t % 0.25) < 0.05
        hats = high * beat / (np.max(np.abs(high)) or 1.0)
    left = 0.8 * bass / 1.5 + 0.4 * hats
    right = 0.7 * bass / 1.5 + 0.5 * np.roll(hats, int(0.01 * sr))
    stereo = np.stack([left, right], axis=1)
    peak = float(np.max(np.abs(stereo))) if n else 1.0
    return (amp * stereo / (peak or 1.0)).astype(np.float32)


def dialogue(lines: Sequence[Line], duration: float, sr: int = SR, music_amp: float | None = 0.05,
             seed: int = 0) -> np.ndarray:
    """Timeline stereo: các câu đặt đúng mốc (giữa hai kênh) cộng nhạc nền (music_amp=None: không nhạc)."""
    n = int(round(duration * sr))
    out = np.zeros((n, 2), np.float32)
    if music_amp:
        out += music_bed(duration, sr, music_amp, seed)
    for i, ln in enumerate(lines):
        x = speech_like(ln.duration, sr, ln.f0, ln.amp, seed + 101 * (i + 1))
        a = int(round(ln.start * sr))
        b = min(n, a + len(x))
        if b > a:
            out[a:b] += x[:b - a, None]
    return out


def write_wav(path: str | Path, data: np.ndarray, sr: int = SR, subtype: str = "PCM_16") -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(path), np.clip(np.asarray(data, np.float32), -1.0, 1.0), sr, subtype=subtype)
    return path


def tts_clip(path: str | Path, seconds: float, sr: int = TTS_SR, f0: float = 180.0, amp: float = 0.3,
             pad: float = 0.05, seed: int = 0) -> Path:
    """Giọng Việt giả như đầu ra khâu tts: lặng pad giây, tiếng seconds giây, lặng pad giây."""
    voice = speech_like(seconds, sr, f0, amp, seed)
    silence = np.zeros(int(round(pad * sr)), np.float32)
    return write_wav(path, np.concatenate([silence, voice, silence]), sr)


# ---- đóng gói bằng ffmpeg ----

def _ffmpeg(args: Sequence[str]) -> None:
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-nostdin", "-loglevel", "error", *args], check=True)


def make_video(path: str | Path, duration: float, audio: str | Path | None = None, size: str = "320x240",
               rate: int = 25, color: str = "navy", vcodec: str | None = None,
               acodec: str | None = None) -> Path:
    """Video nền màu dài duration giây, kèm audio (nếu có). Codec theo đuôi file nếu không chỉ định."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    webm = path.suffix.lower() == ".webm"
    vcodec = vcodec or ("libvpx" if webm else "libx264")
    acodec = acodec or ("libopus" if webm else "aac")
    args = ["-f", "lavfi", "-i", f"color=c={color}:s={size}:r={rate}:d={duration}"]
    if audio is not None:
        args += ["-i", str(audio)]
    args += ["-map", "0:v:0"]
    if audio is not None:
        args += ["-map", "1:a:0", "-c:a", acodec, "-b:a", "128k"]
    args += ["-c:v", vcodec]
    if vcodec == "libx264":
        args += ["-preset", "ultrafast", "-pix_fmt", "yuv420p"]
    elif vcodec == "libvpx":
        args += ["-b:v", "300k", "-deadline", "realtime"]
    args += ["-t", f"{duration}", str(path)]
    _ffmpeg(args)
    return path


def make_audio_only(path: str | Path, audio: str | Path, acodec: str = "aac") -> Path:
    """Container chỉ có luồng tiếng (ví dụ .mp4 hoặc .mkv không có hình)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    _ffmpeg(["-i", str(audio), "-map", "0:a:0", "-c:a", acodec, "-b:a", "128k", str(path)])
    return path


def ffprobe(path: str | Path) -> dict[str, Any]:
    out = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams",
                          str(path)], check=True, capture_output=True, text=True).stdout
    data: dict[str, Any] = json.loads(out)
    return data


def stream_duration(path: str | Path, kind: str = "a") -> float:
    """Độ dài luồng đầu tiên loại kind ("a" hoặc "v"), thiếu thì độ dài của file."""
    data = ffprobe(path)
    codec_type = {"a": "audio", "v": "video"}[kind]
    for s in data.get("streams", []):
        if s.get("codec_type") == codec_type and s.get("duration") not in (None, "N/A"):
            return float(s["duration"])
    return float(data["format"]["duration"])


def decoded_duration(path: str | Path, stream: str = "a:0") -> float:
    """Độ dài luồng tiếng sau khi giải mã (số mẫu / tần số)."""
    out = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-i", str(path), "-map",
                          f"0:{stream}", "-f", "wav", "-c:a", "pcm_s16le", "-"], check=True,
                         capture_output=True).stdout
    import io

    info = sf.info(io.BytesIO(out))
    return float(info.frames) / float(info.samplerate)


def video_md5(path: str | Path) -> str:
    """md5 các gói của luồng hình (copy nguyên vẹn thì trùng với file gốc)."""
    out = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-i", str(path), "-map",
                          "0:v:0", "-c", "copy", "-f", "md5", "-"], check=True, capture_output=True,
                         text=True).stdout
    return out.strip()


def mp4_boxes(path: str | Path) -> list[str]:
    """Tên các hộp mức ngoài cùng của file MP4 theo thứ tự (ftyp, moov, mdat...).

    +faststart thì moov đứng trước mdat."""
    names: list[str] = []
    with open(path, "rb") as f:
        while True:
            head = f.read(8)
            if len(head) < 8:
                break
            size, name = int.from_bytes(head[:4], "big"), head[4:].decode("latin-1")
            names.append(name)
            if size == 1:
                size = int.from_bytes(f.read(8), "big")
                f.seek(size - 16, 1)
            elif size == 0:
                break
            else:
                f.seek(size - 8, 1)
    return names


def assert_preview(path: str | Path, source: str | Path, height: int = 480) -> dict[str, Any]:
    """Bản xem trước: H.264 cao `height` (rộng chẵn, giữ tỉ lệ), AAC stereo, moov trước mdat, dài bằng source
    (lệch dưới 0,1 giây). Trả kết quả ffprobe của bản xem trước."""
    info = ffprobe(path)
    video = [s for s in info["streams"] if s["codec_type"] == "video"]
    audio = [s for s in info["streams"] if s["codec_type"] == "audio"]
    assert len(video) == 1 and video[0]["codec_name"] == "h264" and video[0]["pix_fmt"] == "yuv420p"
    assert int(video[0]["height"]) == height and int(video[0]["width"]) % 2 == 0
    src = ffprobe(source)
    src_v = next(s for s in src["streams"] if s["codec_type"] == "video")
    assert abs(int(video[0]["width"]) - int(src_v["width"]) * height / int(src_v["height"])) <= 2
    assert len(audio) == 1 and audio[0]["codec_name"] == "aac" and int(audio[0]["channels"]) == 2
    boxes = mp4_boxes(path)
    assert "moov" in boxes and "mdat" in boxes and boxes.index("moov") < boxes.index("mdat"), boxes
    assert abs(float(info["format"]["duration"]) - float(src["format"]["duration"])) < 0.1
    return info


# ---- đo ----

def rms_db(x: np.ndarray) -> float:
    x = np.asarray(x, np.float64)
    return float(10 * np.log10(np.mean(x ** 2) + 1e-20))


def band_db(x: np.ndarray, sr: int, lo: float, hi: float) -> float:
    """Năng lượng (dB) của tín hiệu mono trong dải [lo, hi) Hz."""
    x = np.asarray(x, np.float64)
    if x.ndim > 1:
        x = x.mean(axis=1)
    spec = np.abs(np.fft.rfft(x)) ** 2
    freqs = np.fft.rfftfreq(len(x), 1 / sr)
    band = spec[(freqs >= lo) & (freqs < hi)]
    return float(10 * np.log10(band.sum() / max(1, len(x)) ** 2 + 1e-20))


def snr_db(reference: np.ndarray, estimate: np.ndarray) -> float:
    ref = np.asarray(reference, np.float64)
    err = ref - np.asarray(estimate, np.float64)
    return float(10 * np.log10((np.sum(ref ** 2) + 1e-20) / (np.sum(err ** 2) + 1e-20)))


# ---- thư mục job và cfg ----

DEFAULT_OPTIONS: dict[str, Any] = {
    "source_lang": "auto",
    "diarize": {"enabled": True, "min_speakers": None, "max_speakers": None},
    "translation": {"adapter": "llm_api", "max_chars_per_second": 17, "glossary": []},
    "tts": {"adapter": "indextts25_vi", "duration_mode": 2, "default_voice": "clone"},
    "mix": {"ducking_db": -12, "max_atempo": 1.3, "burn_subtitles": False},
}


def new_job(root: str | Path, job_id: str = "job_7k2m9qxa", media: str | Path | None = None,
            ext: str = "mp4", **fields: Any) -> Path:
    """Thư mục job tối thiểu (như API ghi lúc tạo job): input/source.<ext> và job.json."""
    from dubcore.core import jobfile

    job_dir = Path(root) / job_id
    (job_dir / "input").mkdir(parents=True, exist_ok=True)
    rel = jobfile.input_rel(ext)
    if media is not None:
        data = Path(media).read_bytes()
        (job_dir / rel).write_bytes(data)
    options = json.loads(json.dumps(DEFAULT_OPTIONS))
    for key, value in (fields.pop("options", None) or {}).items():
        if isinstance(value, Mapping) and isinstance(options.get(key), dict):
            options[key].update(value)
        else:
            options[key] = value
    job: dict[str, Any] = {
        "schema_version": "1.0", "job_id": job_id, "video": rel, "status": "running", "source_lang": "auto",
        "detected_lang": None, "detected_lang_prob": None, "options": options, "run_no": 1,
        "run": {"run_no": 1, "from_stage": None, "only_stale": False, "keep_manual_edits": True},
        "speakers": {}, "address_matrix": None, "segments": [],
    }
    job.update(fields)
    jobfile.save(job_dir, job)
    return job_dir


def tts_segment(sid: int, start: float, end: float, audio: str | None, pre: float | None = None,
                adapter: str = "mock") -> dict[str, Any]:
    """Câu trong job.json đã qua khâu tts (audio là tts/{id}.wav, None nếu chưa có giọng)."""
    seg: dict[str, Any] = {"id": sid, "start": start, "end": end, "text": f"line {sid}", "speaker": "SPK_0",
                           "vi": f"Câu số {sid}.", "flags": {"too_long": False}}
    if audio is not None:
        seg["tts"] = {"audio": audio, "adapter": adapter, "duration": 0.0,
                      "target_duration": round(end - start, 2), "duration_mode": 2, "strategy": "native",
                      "speed": 1.0, "attempts": 1, "seed": 1234, "hash": f"h{sid}"}
        if pre is not None:
            seg["tts"]["total_speedup"] = pre
            seg["tts"]["pre_speed"] = pre
    return seg


def mix_job(root: Path, name: str, *, ext: str = "mp4", duration: float = 12.0, video: bool = True,
            segments: list[dict[str, Any]] | None = None, clips: dict[str, Path] | None = None,
            music_amp: float = 0.1, size: str = "320x240") -> Path:
    """Thư mục job sẵn sàng cho khâu mix: input/source.<ext>, stems/bgm.wav, tts/*.wav, job.json."""
    from dubcore.core import jobfile

    job_dir = root / name
    (job_dir / "input").mkdir(parents=True, exist_ok=True)
    src_audio = write_wav(root / f"{name}_src.wav", dialogue([Line(1.0, 2.0)], duration))
    if video:
        make_video(job_dir / f"input/source.{ext}", duration, src_audio, size=size)
    else:
        make_audio_only(job_dir / f"input/source.{ext}", src_audio)
    write_wav(job_dir / jobfile.BACKGROUND, music_bed(duration, amp=music_amp))
    for rel, src in (clips or {}).items():
        (job_dir / rel).parent.mkdir(parents=True, exist_ok=True)
        (job_dir / rel).write_bytes(src.read_bytes())
    job = {"schema_version": "1.0", "job_id": "job_7k2m9qxa", "video": f"input/source.{ext}",
           "has_video": video, "duration": duration, "status": "running", "source_lang": "en",
           "background": jobfile.BACKGROUND, "vocals": jobfile.VOCALS,
           "options": json.loads(json.dumps(DEFAULT_OPTIONS)), "run_no": 1, "speakers": {},
           "segments": segments or []}
    jobfile.save(job_dir, job)
    return job_dir


def build_stage_cfg(cfg: Mapping[str, Any], stage: str, job_dir: str | Path, profile: str = "dev",
                    oom_level: int = 0, config_path: str | Path = CONFIG_PATH) -> dict[str, Any]:
    """cfg mà dubcore.run đưa cho run(job_dir, cfg, progress) của khâu (cùng cách dựng với _job_cfg)."""
    from dubcore.core import jobfile
    from dubcore.core.config import default_paths, profile_device, with_default_options, with_default_run
    from dubcore.core.registry import resolve_stage

    job = jobfile.load(job_dir)
    options = job.get("options") or {}
    st = resolve_stage(cfg, stage, profile, oom_level, None, options)
    return {
        "interface_version": "1.0", "command": stage, "stage": stage, "profile": profile,
        "device": profile_device(cfg, profile), "degrade": oom_level, "oom_level": oom_level,
        "adapter": st.get("adapter"), "preset": st.get("adapter"), "job_dir": str(job_dir),
        "run": with_default_run(job.get("run"), job.get("run_no")),
        "options": with_default_options(cfg, options),
        "stages": {stage: st},
        "stages_default": {stage: resolve_stage(cfg, stage, profile, oom_level)},
        "paths": default_paths(cfg), "models_dir": cfg.get("models_dir"), "config_path": str(config_path),
    }


__all__ = [
    "CONFIG_PATH", "DEFAULT_OPTIONS", "HAVE_FFMPEG", "SR", "TTS_SR", "Line", "assert_preview", "band_db",
    "build_stage_cfg", "decoded_duration", "fast_tmpdir", "mix_job", "mp4_boxes", "tts_segment",
    "dialogue", "ffprobe", "make_audio_only", "make_video", "music_bed", "new_job", "rms_db", "snr_db",
    "speech_like", "stream_duration", "tts_clip", "video_md5", "write_wav",
]
