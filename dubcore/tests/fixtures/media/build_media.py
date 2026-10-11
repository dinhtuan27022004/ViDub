"""Dựng media test thật cho dubcore và video mẫu cho scripts/seed_samples.py.

Giọng nói lấy từ google/fleurs (CC-BY-4.0): phần test của en_us, cmn_hans_cn, vi_vn, ja_jp cho media test;
phần validation và test của en_us, cmn_hans_cn cho video mẫu (không lặp câu của clip test). Nhạc nền do script
tự tổng hợp bằng numpy (CC0); hình là nền màu + chữ do ffmpeg drawtext vẽ. FLEURS không có nhãn người nói, nên
script nhúng ECAPA (speechbrain/spkrec-ecapa-voxceleb) rồi gom cụm theo cosine để chọn các câu của cùng một
người; hai người trong một clip test luôn khác giới, người cùng giới trong video mẫu phải có tâm cụm khác hẳn.

Đầu ra (mỗi clip kèm file .json ghi đúng mốc start/end, người nói và lời FLEURS của từng câu):
  <fixtures>/clip_30s_en.mp4, clip_30s_zh.mp4   30 giây, hai người nói xen kẽ, nhạc nền thấp hơn lời ~15 dB
  <fixtures>/clip_music_only.mp4                30 giây chỉ có nhạc (kỳ vọng NO_SPEECH_DETECTED)
  <fixtures>/en_5s.wav zh_5s.wav vi_ref_6s.wav ja_6s.wav music_only.wav silence_pad.wav (16 kHz mono)
  <fixtures>/manifest.json                       sha256, thời lượng, nguồn, giấy phép của mọi file
  <samples>/sample_en_01/, sample_zh_01/         source.mp4 + sample.json (+ ground_truth.json)

Chạy (venv bench có pyarrow, speechbrain, pyloudnorm, scikit-learn; cần ffmpeg; mặc định đọc DUB_DATA_DIR):
  .venvs/bench/bin/python dubcore/tests/fixtures/media/build_media.py [--skip-samples | --skip-fixtures]
Kết quả tất định với cùng phiên bản FLEURS (revision ghim bên dưới) và cùng seed.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

FLEURS_REPO = "google/fleurs"
FLEURS_REVISION = "70bb2e84b976b7e960aa89f1c648e09c59f894dd"
FLEURS_LICENSE = "CC-BY-4.0"
FLEURS_SR = 16000
OUT_SR = 44100
TOP_DB = 40.0  # cùng ngưỡng với speech_span(path, top_db=40) của dubcore
SEED = 1234
SPEECH_LUFS = -20.0
MUSIC_BELOW_SPEECH_DB = 15.0
MUSIC_ONLY_LUFS = -22.0
GENDER = {0: "male", 1: "female", 2: "other"}
GENDER_VI = {"male": "nam", "female": "nữ", "other": "khác"}
VIDEO_SIZE = "640x360"
VIDEO_FPS = 25
BG_COLORS = {"en": "0x1d3557", "zh": "0x3d2c5e", "music": "0x264653"}
MAX_PER_GENDER = 200
MERGE_SIM = 0.5  # tâm hai cụm giống nhau >= mức này thì coi là cùng một người
UTT_LUFS = -23.0


@dataclass
class Utt:
    """Một câu FLEURS đã giải mã và đã tìm mốc lời nói (onset/offset theo mẫu 16 kHz)."""

    fleurs_id: int
    file: str
    gender: str
    text: str
    text_norm: str
    audio: np.ndarray
    onset: int
    offset: int
    split: str = "test"
    emb: np.ndarray | None = None

    @property
    def speech(self) -> np.ndarray:
        return self.audio[self.onset:self.offset]

    @property
    def speech_dur(self) -> float:
        return (self.offset - self.onset) / FLEURS_SR


@dataclass
class Placed:
    """Câu đã đặt vào timeline: mốc tính bằng giây của clip."""

    utt: Utt
    speaker: str
    start: float

    @property
    def end(self) -> float:
        return self.start + self.utt.speech_dur


@dataclass
class Speaker:
    gender: str
    pool: list[Utt] = field(default_factory=list)
    mean_sim: float = 0.0
    min_sim: float = 0.0


# ----------------------------------------------------------------------------------------------------------
# FLEURS
# ----------------------------------------------------------------------------------------------------------


def fleurs_parquet(config: str, cache: Path | None, split: str = "test") -> Path:
    """Tìm file parquet của FLEURS trong cache HF; không có thì tải về cache (revision ghim)."""
    rel = f"parquet-data/{config}/{split}-00000-of-00001.parquet"
    roots = [cache] if cache else []
    roots += [Path(os.environ.get("HF_HUB_CACHE", "")), Path.home() / ".cache/huggingface/hub"]
    for root in roots:
        if not root or not str(root):
            continue
        p = root / "datasets--google--fleurs" / "snapshots" / FLEURS_REVISION / rel
        if p.is_file():
            return p
    from huggingface_hub import hf_hub_download

    return Path(hf_hub_download(FLEURS_REPO, rel, repo_type="dataset", revision=FLEURS_REVISION))


def speech_bounds(x: np.ndarray, sr: int, top_db: float = TOP_DB) -> tuple[int, int]:
    """Mốc đầu/cuối lời nói: khung 25 ms bước 10 ms, giữ khung có RMS trong top_db dB so với khung to nhất."""
    frame, hop = int(0.025 * sr), int(0.010 * sr)
    if len(x) < frame:
        return 0, len(x)
    n = 1 + (len(x) - frame) // hop
    idx = np.arange(frame)[None, :] + hop * np.arange(n)[:, None]
    rms = np.sqrt(np.mean(x[idx] ** 2, axis=1) + 1e-12)
    db = 20 * np.log10(rms)
    keep = np.flatnonzero(db >= db.max() - top_db)
    start = int(keep[0] * hop)
    end = int(min(len(x), keep[-1] * hop + frame))
    return start, end


def load_fleurs(config: str, cache: Path | None, min_s: float, max_s: float,
                split: str = "test") -> list[Utt]:
    import pyarrow.parquet as pq
    import soundfile as sf

    table = pq.read_table(fleurs_parquet(config, cache, split),
                          columns=["id", "path", "audio", "raw_transcription", "transcription", "gender"])
    out: list[Utt] = []
    for row in sorted(table.to_pylist(), key=lambda r: (r["id"], r["path"])):
        audio, sr = sf.read(io.BytesIO(row["audio"]["bytes"]), dtype="float32")
        if audio.ndim > 1:
            audio = audio.mean(axis=1)
        if sr != FLEURS_SR:
            raise RuntimeError(f"FLEURS {config}: sample rate {sr} khác {FLEURS_SR}")
        onset, offset = speech_bounds(audio, sr)
        utt = Utt(fleurs_id=int(row["id"]), file=Path(row["path"]).name, gender=GENDER[int(row["gender"])],
                  text=row["raw_transcription"].strip(), text_norm=row["transcription"].strip(), audio=audio,
                  onset=onset, offset=offset, split=split)
        if min_s <= utt.speech_dur <= max_s and utt.gender in ("male", "female"):
            out.append(utt)
    return out


# ----------------------------------------------------------------------------------------------------------
# Gom cụm người nói bằng ECAPA
# ----------------------------------------------------------------------------------------------------------


def embed(utts: list[Utt], ecapa_dir: Path, workdir: Path) -> None:
    import torch
    from speechbrain.inference.speaker import EncoderClassifier

    torch.set_num_threads(min(8, os.cpu_count() or 1))
    clf = EncoderClassifier.from_hparams(source=str(ecapa_dir), savedir=str(workdir / "ecapa"),
                                         run_opts={"device": "cpu"})
    with torch.inference_mode():
        for u in utts:
            e = clf.encode_batch(torch.from_numpy(u.speech.copy())[None]).squeeze().numpy().astype(np.float64)
            u.emb = e / np.linalg.norm(e)


def limit_per_gender(utts: list[Utt], limit: int) -> list[Utt]:
    """Giữ tối đa limit câu mỗi giới (theo thứ tự id) để thời gian nhúng ECAPA trên CPU có giới hạn."""
    out: list[Utt] = []
    for gender in ("male", "female"):
        out += [u for u in utts if u.gender == gender][:limit]
    return out


def speaker_clusters(utts: list[Utt], gender: str) -> list[Speaker]:
    """Cụm câu cùng giới có độ giống ECAPA cao; mỗi cụm coi là một người nói. Xếp cụm lớn và chặt trước."""
    from sklearn.cluster import AgglomerativeClustering

    pool = [u for u in utts if u.gender == gender and u.emb is not None]
    if len(pool) < 2:
        return []
    emb = np.stack([u.emb for u in pool])  # type: ignore[misc]
    # Ngưỡng khoảng cách 0,25 (cosine trung bình >= 0,75) cho cụm ban đầu chặt.
    labels = AgglomerativeClustering(n_clusters=None, metric="cosine", linkage="average",
                                     distance_threshold=0.25).fit(emb).labels_
    # Gộp các cụm có tâm gần nhau (cosine >= MERGE_SIM): average linkage hay tách một người thành vài cụm.
    # Trên FLEURS en_us và cmn_hans_cn, tâm các cụm của cùng một người giống nhau >= 0,62, của hai người
    # khác nhau <= 0,35.
    groups = [[i for i in range(len(pool)) if labels[i] == lab] for lab in sorted(set(labels.tolist()))]
    merged = True
    while merged:
        merged = False
        cents = [emb[g].mean(axis=0) / np.linalg.norm(emb[g].mean(axis=0)) for g in groups]
        for a in range(len(groups)):
            for b in range(a + 1, len(groups)):
                if float(cents[a] @ cents[b]) >= MERGE_SIM:
                    groups[a] = groups[a] + groups[b]
                    del groups[b]
                    merged = True
                    break
            if merged:
                break
    speakers: list[Speaker] = []
    for members in groups:
        if len(members) < 3:
            continue
        sim = emb[members] @ emb[members].T
        # Bỏ câu lệch: độ giống trung bình với phần còn lại của cụm dưới 0,6.
        mean_to_rest = (sim.sum(axis=1) - 1.0) / (len(members) - 1)
        core = [m for m, s in zip(members, mean_to_rest, strict=True) if s >= 0.6]
        if len(core) < 3:
            continue
        csim = emb[core] @ emb[core].T
        iu = np.triu_indices(len(core), 1)
        speakers.append(Speaker(gender=gender, pool=[pool[i] for i in core], mean_sim=float(csim[iu].mean()),
                                min_sim=float(csim[iu].min())))
    speakers.sort(key=lambda s: (-len(s.pool), -s.mean_sim))
    return speakers


def centroid(spk: Speaker) -> np.ndarray:
    c = np.mean(np.stack([u.emb for u in spk.pool]), axis=0)  # type: ignore[misc]
    return c / np.linalg.norm(c)


def choose_speakers(clusters: dict[str, list[Speaker]], roles: Sequence[Sequence[str]], counts: Sequence[int],
                    used: set[int], max_cross_sim: float = 0.35) -> list[Speaker]:
    """Chọn một cụm cho mỗi vai: theo thứ tự giới ưu tiên rồi thứ hạng cụm; cụm phải còn đủ câu chưa dùng và
    khác hẳn các người đã chọn (cosine giữa tâm cụm < max_cross_sim) để chắc chắn là người khác."""
    chosen: list[Speaker] = []
    for genders, need in zip(roles, counts, strict=True):
        pick = None
        for gender in genders:
            for spk in clusters[gender]:
                if any(spk is x for x in chosen):
                    continue
                if sum(u.fleurs_id not in used for u in spk.pool) < need:
                    continue
                if any(float(centroid(spk) @ centroid(x)) >= max_cross_sim for x in chosen):
                    continue
                pick = spk
                break
            if pick is not None:
                break
        if pick is None:
            raise RuntimeError(f"không đủ người nói {'/'.join(genders)} có {need} câu chưa dùng")
        chosen.append(pick)
    return chosen


# ----------------------------------------------------------------------------------------------------------
# Dựng timeline
# ----------------------------------------------------------------------------------------------------------


def plan_turns(roles: Sequence[Speaker], pattern: Sequence[int], total: float, lead: float, min_tail: float,
               gap_range: tuple[float, float], used: set[int]) -> list[tuple[int, Utt]]:
    """Chọn câu cho từng lượt nói sao cho tổng lời vừa khung clip.

    Tổng lời S (T = total) phải nằm trong
    [T - lead - min_tail - gap_max·(n-1) - 0,8 ; T - lead - min_tail - gap_min·(n-1)]
    để khoảng nghỉ đều nằm trong gap_range. Mỗi người nói lấy các câu có độ dài gần mức trung bình đích nhất;
    nếu S vượt khung thì lần lượt thay câu dài nhất bằng câu ngắn hơn chưa dùng của cùng người (ngược lại
    khi S thiếu); vẫn không vừa thì bỏ lượt cuối của mẫu và thử lại. Mỗi id câu FLEURS dùng tối đa một lần.
    """
    pattern = list(pattern)
    while len(pattern) >= 2:
        n = len(pattern)
        s_max = total - lead - min_tail - gap_range[0] * (n - 1)
        s_min = max(0.0, total - lead - min_tail - gap_range[1] * (n - 1) - 0.8)
        target = (s_min + s_max) / 2 / n
        picks: dict[int, list[Utt]] = {}
        avail: dict[int, list[Utt]] = {}
        taken = set(used)  # mỗi câu FLEURS (id câu) chỉ xuất hiện một lần trong clip
        ok = True
        for role in sorted(set(pattern)):
            need = pattern.count(role)
            cands: list[Utt] = []
            for u in sorted(roles[role].pool, key=lambda u: (abs(u.speech_dur - target), u.fleurs_id)):
                if u.fleurs_id not in taken and all(u.fleurs_id != c.fleurs_id for c in cands):
                    cands.append(u)
            if len(cands) < need:
                ok = False
                break
            picks[role], avail[role] = cands[:need], cands[need:]
            taken.update(u.fleurs_id for u in picks[role])
            avail[role] = [u for u in avail[role] if u.fleurs_id not in taken]
        if not ok:
            pattern = pattern[:-1]
            continue

        def total_speech(chosen: dict[int, list[Utt]]) -> float:
            return sum(u.speech_dur for us in chosen.values() for u in us)

        for _ in range(64):
            speech = total_speech(picks)
            if s_min <= speech <= s_max:
                break
            too_long = speech > s_max
            # Câu cần thay: dài nhất (khi thừa) hoặc ngắn nhất (khi thiếu) trong các câu đã chọn.
            role, utt = (max if too_long else min)(((r, u) for r, us in picks.items() for u in us),
                                                   key=lambda ru: ru[1].speech_dur)
            in_use = {u.fleurs_id for us in picks.values() for u in us}
            better = [u for u in avail[role] if u.fleurs_id not in in_use
                      and (u.speech_dur < utt.speech_dur if too_long else u.speech_dur > utt.speech_dur)]
            if not better:
                break
            repl = (max if too_long else min)(better, key=lambda u: u.speech_dur)
            picks[role][picks[role].index(utt)] = repl
            avail[role].remove(repl)
            avail[role].append(utt)
        if s_min <= total_speech(picks) <= s_max:
            queues = {r: list(us) for r, us in picks.items()}
            return [(role, queues[role].pop(0)) for role in pattern]
        pattern = pattern[:-1]
    raise RuntimeError("không chọn được câu vừa khung clip")


def layout(chosen: list[tuple[int, Utt]], names: Sequence[str], total: float, lead: float,
           gap_range: tuple[float, float], min_tail: float) -> list[Placed]:
    """Đặt các câu lên timeline: đầu clip lead giây nhạc, khoảng nghỉ đều trong gap_range,
    đuôi >= min_tail."""
    speech = sum(u.speech_dur for _, u in chosen)
    n = len(chosen)
    gap = (total - lead - min_tail - speech) / max(1, n - 1)
    gap = float(np.clip(gap, *gap_range))
    if lead + speech + gap * (n - 1) + min_tail > total + 1e-6:
        raise RuntimeError(f"tổng lời {speech:.2f}s quá dài cho clip {total}s")
    placed: list[Placed] = []
    t = lead
    for role, u in chosen:
        placed.append(Placed(utt=u, speaker=names[role], start=round(t, 3)))
        t += u.speech_dur + gap
    return placed


def resample_16k_to_44k(x: np.ndarray) -> np.ndarray:
    from scipy.signal import resample_poly

    return resample_poly(x, OUT_SR // 100, FLEURS_SR // 100).astype(np.float32)


def render_speech(placed: list[Placed], total: float) -> np.ndarray:
    """Track lời nói mono 44,1 kHz: chép đúng đoạn lời (onset..offset) của mỗi câu vào mốc start."""
    import pyloudnorm as pyln

    meter = pyln.Meter(FLEURS_SR)
    out = np.zeros(int(round(total * OUT_SR)), dtype=np.float32)
    for p in placed:
        # Bản ghi FLEURS chênh nhau tới 15 dB: chuẩn hoá từng câu về UTT_LUFS để giọng nhỏ không chìm
        # dưới nhạc.
        raw = p.utt.speech.astype(np.float64)
        lufs = meter.integrated_loudness(raw)
        if not np.isfinite(lufs):
            raise RuntimeError(f"không đo được độ to câu FLEURS {p.utt.file}")
        seg = resample_16k_to_44k((raw * 10 ** ((UTT_LUFS - lufs) / 20)).astype(np.float32))
        # Vuốt 5 ms hai đầu để không có tiếng tách khi cắt giữa khung.
        ramp = min(len(seg) // 2, int(0.005 * OUT_SR))
        if ramp:
            win = np.linspace(0.0, 1.0, ramp, dtype=np.float32)
            seg[:ramp] *= win
            seg[-ramp:] *= win[::-1]
        a = int(round(p.start * OUT_SR))
        out[a:a + len(seg)] += seg[: len(out) - a]
    return out


# ----------------------------------------------------------------------------------------------------------
# Nhạc nền tổng hợp (CC0)
# ----------------------------------------------------------------------------------------------------------


def _midi_hz(m: float) -> float:
    return 440.0 * 2.0 ** ((m - 69.0) / 12.0)


def synth_music(total: float, seed: int, progression: Sequence[Sequence[int]],
                bpm: float = 92.0) -> np.ndarray:
    """Nhạc nền stereo 44,1 kHz: pad hợp âm, bass gảy, arpeggio, kick và hi-hat. Tất định theo seed."""
    rng = np.random.default_rng(seed)
    n = int(round(total * OUT_SR))
    left = np.zeros(n)
    right = np.zeros(n)
    beat = 60.0 / bpm
    bar = 4 * beat
    release = 0.6

    def add(sig: np.ndarray, start: float, gain_l: float, gain_r: float) -> None:
        a = int(round(start * OUT_SR))
        if a >= n:
            return
        b = min(n, a + len(sig))
        left[a:b] += gain_l * sig[: b - a]
        right[a:b] += gain_r * sig[: b - a]

    n_bars = int(np.ceil(total / bar))
    for b in range(n_bars):
        chord = progression[b % len(progression)]
        t0 = b * bar
        tt = np.arange(int((bar + release) * OUT_SR)) / OUT_SR
        env = np.clip(tt / 0.25, 0, 1) * np.where(tt < bar, 1.0, np.clip(1 - (tt - bar) / release, 0, 1))
        env *= 0.75 + 0.25 * np.exp(-tt / 0.4)
        for k, m in enumerate(chord):
            f = _midi_hz(m)
            ph = rng.uniform(0, 2 * np.pi, size=2)
            voice_l = np.sin(2 * np.pi * f * tt + ph[0]) + 0.3 * np.sin(4 * np.pi * f * tt)
            voice_r = np.sin(2 * np.pi * f * 1.002 * tt + ph[1]) + 0.3 * np.sin(4 * np.pi * f * 1.002 * tt)
            add(env * voice_l * 0.10, t0, 1.0 - 0.15 * k, 0.0)
            add(env * voice_r * 0.10, t0, 0.0, 0.7 + 0.15 * k)
        root = _midi_hz(chord[0] - 24)
        for beat_i in (0, 2, 2.5):
            tb = np.arange(int(0.6 * OUT_SR)) / OUT_SR
            pluck = np.sin(2 * np.pi * root * tb) * np.exp(-tb / 0.30) * 0.35
            add(pluck, t0 + beat_i * beat, 1.0, 1.0)
        for e in range(8):
            m = chord[e % len(chord)] + (12 if e >= 4 else 0)
            te = np.arange(int(0.35 * OUT_SR)) / OUT_SR
            tri = 2 / np.pi * np.arcsin(np.sin(2 * np.pi * _midi_hz(m) * te))
            note = tri * np.exp(-te / 0.12) * 0.05
            pan = 0.5 + 0.4 * np.sin(e)
            add(note, t0 + e * beat / 2, 1 - pan, pan)
        for beat_i in (0, 2):
            tk = np.arange(int(0.25 * OUT_SR)) / OUT_SR
            kick = np.sin(2 * np.pi * (50 * tk + 70 * 0.05 * (1 - np.exp(-tk / 0.05)))) * np.exp(-tk / 0.12)
            add(kick * 0.45, t0 + beat_i * beat, 1.0, 1.0)
        for e in range(8):
            th = np.arange(int(0.05 * OUT_SR)) / OUT_SR
            noise = np.diff(rng.standard_normal(len(th) + 1))
            hat = noise * np.exp(-th / 0.015) * (0.05 if e % 2 else 0.03)
            add(hat, t0 + e * beat / 2, 0.6, 0.4)
    stereo = np.stack([left, right], axis=1)
    fade_in, fade_out = int(0.5 * OUT_SR), int(1.0 * OUT_SR)
    stereo[:fade_in] *= np.linspace(0, 1, fade_in)[:, None]
    stereo[-fade_out:] *= np.linspace(1, 0, fade_out)[:, None]
    return stereo.astype(np.float32)


def loudness(x: np.ndarray) -> float:
    import pyloudnorm as pyln

    return float(pyln.Meter(OUT_SR).integrated_loudness(x))


def gain_to(x: np.ndarray, target_lufs: float) -> np.ndarray:
    return (x * 10 ** ((target_lufs - loudness(x)) / 20)).astype(np.float32)


def mix(speech_mono: np.ndarray | None, music: np.ndarray) -> tuple[np.ndarray, dict[str, float]]:
    """Trộn lời (giữa) với nhạc stereo: lời -20 LUFS, nhạc thấp hơn lời 15 LU; giới hạn đỉnh -1 dBFS."""
    info: dict[str, float] = {}
    if speech_mono is None:
        out = gain_to(music, MUSIC_ONLY_LUFS)
        info["music_lufs"] = round(loudness(out), 2)
    else:
        speech = gain_to(np.stack([speech_mono, speech_mono], axis=1), SPEECH_LUFS)
        bgm = gain_to(music, SPEECH_LUFS - MUSIC_BELOW_SPEECH_DB)
        info["speech_lufs"] = round(loudness(speech), 2)
        info["music_lufs"] = round(loudness(bgm), 2)
        info["music_below_speech_db"] = round(info["speech_lufs"] - info["music_lufs"], 2)
        out = speech + bgm
    peak = float(np.abs(out).max())
    limit = 10 ** (-1 / 20)
    if peak > limit:
        out = out * (limit / peak)
        info["peak_scaled_db"] = round(20 * np.log10(limit / peak), 2)
    info["mix_lufs"] = round(loudness(out), 2)
    return out.astype(np.float32), info


# ----------------------------------------------------------------------------------------------------------
# Video (ffmpeg) và ghi file
# ----------------------------------------------------------------------------------------------------------


def find_font() -> str:
    for query in ("DejaVu Sans", "Noto Sans"):
        try:
            path = subprocess.run(["fc-match", "-f", "%{file}", query], check=True, capture_output=True,
                                  text=True).stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            continue
        if path and Path(path).is_file():
            return path
    for path in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/TTF/DejaVuSans.ttf"):
        if Path(path).is_file():
            return path
    raise RuntimeError("không tìm thấy font DejaVu Sans/Noto Sans cho drawtext")


def write_mp4(path: Path, audio: np.ndarray, total: float, title: str,
              captions: list[tuple[float, float, str]], color: str, comment: str, workdir: Path,
              bitrate: str = "128k") -> None:
    """Ghi MP4 (H.264 + AAC 44,1 kHz stereo): nền màu, dòng tiêu đề, chú thích người nói theo mốc, đồng hồ."""
    import soundfile as sf

    wav = workdir / f"{path.stem}.wav"
    sf.write(wav, audio, OUT_SR, subtype="PCM_16")
    font = find_font()
    filters: list[str] = []
    title_file = workdir / f"{path.stem}.title.txt"
    title_file.write_text(title, encoding="utf-8")
    filters.append(f"drawtext=fontfile={font}:textfile={title_file}:fontsize=20:fontcolor=white@0.85:"
                   "x=(w-tw)/2:y=24")
    for k, (start, end, text) in enumerate(captions):
        cap = workdir / f"{path.stem}.cap{k}.txt"
        cap.write_text(text, encoding="utf-8")
        filters.append(f"drawtext=fontfile={font}:textfile={cap}:fontsize=38:fontcolor=0xffd166:"
                       f"x=(w-tw)/2:y=(h-th)/2:enable='between(t,{start:.3f},{end:.3f})'")
    filters.append(f"drawtext=fontfile={font}:text='%{{pts\\:hms}}':fontsize=18:fontcolor=white@0.7:"
                   "x=w-tw-16:y=h-th-12")
    tmp = path.with_name(path.name + ".part.mp4")
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
           "-f", "lavfi", "-i", f"color=c={color}:s={VIDEO_SIZE}:r={VIDEO_FPS}:d={total}",
           "-i", str(wav), "-filter_complex", "[0:v]" + ",".join(filters) + "[v]",
           "-map", "[v]", "-map", "1:a", "-c:v", "libx264", "-preset", "medium", "-crf", "30",
           "-pix_fmt", "yuv420p", "-g", str(2 * VIDEO_FPS), "-c:a", "aac", "-b:a", bitrate,
           "-ar", str(OUT_SR), "-ac", "2", "-t", f"{total}", "-movflags", "+faststart", "-map_metadata", "-1",
           "-metadata", f"title={title}", "-metadata", f"comment={comment}", "-fflags", "+bitexact",
           "-flags:v", "+bitexact", "-flags:a", "+bitexact", str(tmp)]
    subprocess.run(cmd, check=True)
    os.replace(tmp, path)


def write_json(path: Path, data: Any) -> None:
    tmp = path.with_name(path.name + ".part")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def write_wav(path: Path, audio: np.ndarray, sr: int) -> None:
    import soundfile as sf

    tmp = path.with_name(path.name + ".part.wav")
    sf.write(tmp, audio, sr, subtype="PCM_16")
    os.replace(tmp, path)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ffprobe_duration(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                          "default=nw=1:nk=1", str(path)], check=True, capture_output=True, text=True).stdout
    return round(float(out.strip()), 3)


def fleurs_source(config: str, split: str = "test") -> dict[str, str]:
    return {"dataset": FLEURS_REPO, "config": config, "split": split, "revision": FLEURS_REVISION,
            "license": FLEURS_LICENSE}


def utt_record(p: Placed, lang: str) -> dict[str, Any]:
    return {"start": round(p.start, 3), "end": round(p.end, 3), "speaker": p.speaker, "text": p.utt.text,
            "text_norm": p.utt.text_norm, "language": lang, "gender": p.utt.gender,
            "fleurs_id": p.utt.fleurs_id, "fleurs_file": p.utt.file, "fleurs_split": p.utt.split}


# ----------------------------------------------------------------------------------------------------------
# Các sản phẩm
# ----------------------------------------------------------------------------------------------------------

PROG_A = [[60, 64, 67], [57, 60, 64], [53, 57, 60], [55, 59, 62]]  # C - Am - F - G
PROG_B = [[57, 60, 64], [53, 57, 60], [48, 52, 55], [55, 59, 62]]  # Am - F - C - G
PROG_C = [[62, 65, 69], [58, 62, 65], [60, 64, 67], [57, 61, 64]]  # Dm - Bb - C - A


def build_dialog(name: str, lang: str, config: str, speakers: list[Speaker], pattern: list[int], total: float,
                 used: set[int], workdir: Path, out_mp4: Path, seed: int, progression: list[list[int]],
                 title: str, bitrate: str = "128k") -> dict[str, Any]:
    names = [f"spk_{i}" for i in range(len(speakers))]
    lead, min_tail, gaps = 1.0, 0.8, (0.4, 1.2)
    chosen = plan_turns(speakers, pattern, total, lead, min_tail, gaps, used)
    placed = layout(chosen, names, total, lead, gaps, min_tail=min_tail)
    for _, u in chosen:
        used.add(u.fleurs_id)
    split = ",".join(sorted({p.utt.split for p in placed}))
    speech = render_speech(placed, total)
    music = synth_music(total, seed=seed, progression=progression)
    audio, levels = mix(speech, music)
    captions = [(p.start, p.end, f"Nhân vật {int(p.speaker.split('_')[1]) + 1} ({GENDER_VI[p.utt.gender]})")
                for p in placed]
    comment = (f"Lời nói: google/fleurs {config} {split} ({FLEURS_LICENSE}); "
               "nhạc nền tổng hợp bằng numpy (CC0); dựng bởi dubcore/tests/fixtures/media/build_media.py")
    write_mp4(out_mp4, audio, total, title, captions, BG_COLORS[lang], comment, workdir, bitrate)
    return {
        "clip": out_mp4.name, "duration": total, "language": lang, "sample_rate": OUT_SR, "channels": 2,
        "video": {"size": VIDEO_SIZE, "fps": VIDEO_FPS, "codec": "h264"}, "audio_codec": "aac",
        "license": f"Lời nói {FLEURS_LICENSE} (google/fleurs); nhạc nền và hình do script tạo (CC0)",
        "source": fleurs_source(config, split),
        "music": {"type": "synth", "seed": seed, "relative_level_db": -MUSIC_BELOW_SPEECH_DB, **levels},
        "speakers": {n: {"gender": s.gender, "ecapa_mean_sim": round(s.mean_sim, 3),
                         "ecapa_min_sim": round(s.min_sim, 3),
                         "fleurs_ids": sorted(p.utt.fleurs_id for p in placed if p.speaker == n)}
                     for n, s in zip(names, speakers, strict=True)},
        "utterances": [utt_record(p, lang) for p in placed],
        "notes": "start/end là mốc lời nói thật (cắt theo ngưỡng 40 dB như speech_span), không gồm "
                 "khoảng lặng. Nhãn spk_n chỉ để chấm: so với kết quả diarize phải ghép nhãn tối ưu.",
    }


def single_wav(utt: Utt, pad_before: float, pad_after: float) -> tuple[np.ndarray, float, float]:
    a = np.zeros(int(pad_before * FLEURS_SR), dtype=np.float32)
    b = np.zeros(int(pad_after * FLEURS_SR), dtype=np.float32)
    x = np.concatenate([a, utt.speech.astype(np.float32), b])
    peak = float(np.abs(x).max())
    if peak > 0.89:
        x *= 0.89 / peak
    return x, round(pad_before, 3), round(pad_before + utt.speech_dur, 3)


def pick_single(utts: list[Utt], target: float, used: set[int]) -> Utt:
    cands = [u for u in utts if u.fleurs_id not in used]
    best = min(cands, key=lambda u: (abs(u.speech_dur - target), u.fleurs_id))
    used.add(best.fleurs_id)
    return best


def main(argv: list[str] | None = None) -> int:
    here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--fixtures-dir", type=Path, default=here)
    data_dir = Path(os.environ.get("DUB_DATA_DIR", "/data"))
    ap.add_argument("--samples-dir", type=Path, default=data_dir / "samples")
    ap.add_argument("--ecapa", type=Path, default=data_dir / "models" / "spkrec-ecapa-voxceleb")
    ap.add_argument("--hf-cache", type=Path, default=None, help="thư mục hub của cache HF chứa google/fleurs")
    ap.add_argument("--skip-samples", action="store_true", help="không dựng video mẫu")
    ap.add_argument("--skip-fixtures", action="store_true", help="chỉ dựng video mẫu")
    args = ap.parse_args(argv)
    if shutil.which("ffmpeg") is None:
        sys.exit("cần ffmpeg trên PATH")
    fixtures: Path = args.fixtures_dir
    fixtures.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="vidub-media-") as tmp:
        work = Path(tmp)
        if not args.skip_fixtures:
            build_fixtures(fixtures, args.hf_cache, args.ecapa, work)
        if not args.skip_samples:
            build_samples(args.samples_dir, args.hf_cache, args.ecapa, work, fixtures)
    return 0


def build_fixtures(fixtures: Path, hf_cache: Path | None, ecapa: Path, work: Path) -> None:
    """Media test trong dubcore/tests/fixtures/media (phần test của FLEURS)."""
    manifest: list[dict[str, Any]] = []
    print("Đọc FLEURS và nhúng ECAPA...", file=sys.stderr)
    langs = {"en": "en_us", "zh": "cmn_hans_cn"}
    pools: dict[str, list[Utt]] = {}
    clusters: dict[str, dict[str, list[Speaker]]] = {}
    for lang, cfg in langs.items():
        pools[lang] = limit_per_gender(load_fleurs(cfg, hf_cache, 2.0, 7.0), MAX_PER_GENDER)
        embed(pools[lang], ecapa, work)
        clusters[lang] = {g: speaker_clusters(pools[lang], g) for g in ("male", "female")}
        for g, cl in clusters[lang].items():
            print(f"  {cfg} {g}: {[(len(s.pool), round(s.mean_sim, 2)) for s in cl[:4]]}", file=sys.stderr)

    used: dict[str, set[int]] = {"en": set(), "zh": set()}
    # 1) clip 30 giây: nam (spk_0) và nữ (spk_1) xen kẽ A B A B A B.
    for lang, cfg in langs.items():
        pattern = [0, 1, 0, 1, 0, 1]
        spk = choose_speakers(clusters[lang], [["male"], ["female"]], [3, 3], used[lang])
        out = fixtures / f"clip_30s_{lang}.mp4"
        gt = build_dialog(out.stem, lang, cfg, spk, pattern, 30.0, used[lang], work, out,
                          seed=SEED + (0 if lang == "en" else 1),
                          progression=PROG_A if lang == "en" else PROG_B,
                          title=f"ViDub · {out.stem} · FLEURS {cfg} (CC-BY-4.0)")
        write_json(out.with_suffix(".json"), gt)
        manifest.append({"file": out.name, "kind": "video", "ground_truth": out.with_suffix(".json").name,
                         "duration": ffprobe_duration(out), "language": lang, "speakers": 2,
                         "utterances": len(gt["utterances"]), "license": gt["license"]})
        print(f"  {out.name}: {len(gt['utterances'])} câu, nhạc {gt['music']}", file=sys.stderr)

    # 2) clip chỉ có nhạc.
    out = fixtures / "clip_music_only.mp4"
    audio, levels = mix(None, synth_music(30.0, seed=SEED + 2, progression=PROG_C, bpm=100.0))
    write_mp4(out, audio, 30.0, "ViDub · clip_music_only · nhạc tổng hợp (CC0)", [], BG_COLORS["music"],
              "Nhạc nền tổng hợp bằng numpy (CC0); dựng bởi build_media.py", work)
    write_json(out.with_suffix(".json"), {
        "clip": out.name, "duration": 30.0, "language": None, "sample_rate": OUT_SR, "channels": 2,
        "license": "CC0 (nhạc và hình do script tạo)", "music": {"type": "synth", "seed": SEED + 2, **levels},
        "speakers": {}, "utterances": [], "expected_error": "NO_SPEECH_DETECTED",
        "notes": "Không có lời nói: khâu asr phải báo NO_SPEECH_DETECTED (mã thoát 12)."})
    manifest.append({"file": out.name, "kind": "video", "ground_truth": out.with_suffix(".json").name,
                     "duration": ffprobe_duration(out), "language": None, "speakers": 0, "utterances": 0,
                     "license": "CC0"})

    # 3) wav ngắn 16 kHz mono cho test adapter (en_5s, zh_5s, vi_ref_6s, ja_6s, music_only, silence_pad).
    singles: list[tuple[str, str, str, float, float, float]] = [
        ("en_5s.wav", "en", "en_us", 4.6, 0.2, 0.2),
        ("zh_5s.wav", "zh", "cmn_hans_cn", 4.6, 0.2, 0.2),
        ("vi_ref_6s.wav", "vi", "vi_vn", 6.0, 0.1, 0.1),
        # FLEURS ja_jp không có câu dưới khoảng 6 s nên file này dài hơn en/zh (vai trò như fr_5s.wav).
        ("ja_6s.wav", "ja", "ja_jp", 6.0, 0.2, 0.2),
        ("silence_pad.wav", "vi", "vi_vn", 3.0, 1.0, 1.5),
    ]
    extra_pools: dict[str, list[Utt]] = {}
    single_used: dict[str, set[int]] = {}
    for fname, lang, cfg, target, pad_a, pad_b in singles:
        if lang in pools:
            pool = pools[lang]
        else:
            if cfg not in extra_pools:
                extra_pools[cfg] = load_fleurs(cfg, hf_cache, 2.0, 8.0)
            pool = extra_pools[cfg]
        taken = single_used.setdefault(cfg, set(used.get(lang, set())))
        utt = pick_single(pool, target, taken)
        x, s0, s1 = single_wav(utt, pad_a, pad_b)
        path = fixtures / fname
        write_wav(path, x, FLEURS_SR)
        manifest.append({"file": fname, "kind": "audio", "duration": round(len(x) / FLEURS_SR, 3),
                         "sample_rate": FLEURS_SR, "channels": 1, "language": lang, "text": utt.text,
                         "text_norm": utt.text_norm, "gender": utt.gender, "speech_start": s0,
                         "speech_end": s1, "source": {**fleurs_source(cfg), "fleurs_id": utt.fleurs_id,
                                                      "fleurs_file": utt.file},
                         "license": FLEURS_LICENSE})
    music16 = synth_music(5.0, seed=SEED + 3, progression=PROG_A).mean(axis=1)
    from scipy.signal import resample_poly

    music16 = resample_poly(music16, 160, 441).astype(np.float32)
    music16 *= 10 ** (-12 / 20) / max(1e-9, float(np.abs(music16).max()))
    write_wav(fixtures / "music_only.wav", music16, FLEURS_SR)
    manifest.append({"file": "music_only.wav", "kind": "audio",
                     "duration": round(len(music16) / FLEURS_SR, 3), "sample_rate": FLEURS_SR,
                     "channels": 1, "language": None, "text": "", "expected_error": "NO_SPEECH_DETECTED",
                     "license": "CC0"})

    for item in manifest:
        item["sha256"] = sha256(fixtures / item["file"])
        item["size_bytes"] = (fixtures / item["file"]).stat().st_size
    write_json(fixtures / "manifest.json", {
        "generator": "dubcore/tests/fixtures/media/build_media.py", "seed": SEED,
        "fleurs_revision": FLEURS_REVISION, "files": manifest})



def fixture_sentence_ids(gt_path: Path) -> set[int]:
    """Câu FLEURS đã dùng trong clip test (để video mẫu không lặp lại)."""
    if not gt_path.is_file():
        return set()
    return {int(u["fleurs_id"]) for u in json.loads(gt_path.read_text(encoding="utf-8"))["utterances"]}


def build_samples(samples_dir: Path, hf_cache: Path | None, ecapa: Path, work: Path, fixtures: Path) -> None:
    """Video mẫu 60 giây từ phần validation và test của FLEURS, không dùng lại câu nào của clip test.

    Phần test của cmn_hans_cn chỉ có một giọng nam và một giọng nữ đủ câu, nên gom chung hai phần để có đủ ba
    người nói khác nhau (cosine giữa tâm cụm < 0,35) cho video mẫu tiếng Trung."""
    samples_dir.mkdir(parents=True, exist_ok=True)
    specs = [
        # (thư mục, ngôn ngữ, config, tiêu đề, demo_job_id, người nói, mẫu lượt, seed, hợp âm)
        ("sample_zh_01", "zh", "cmn_hans_cn", "Phim mẫu 01", "job_7k2m9qxa",
         [["male"], ["female"], ["male", "female"]], [0, 1, 0, 2, 1, 2, 0, 1, 2, 1, 0, 2], 60.0, SEED + 10,
         PROG_C),
        ("sample_en_01", "en", "en_us", "Phim mẫu 02", "job_2h7k4m9p",
         [["male"], ["female"]], [0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1], 60.0, SEED + 11, PROG_B),
    ]
    for dirname, lang, cfg, title, job_id, roles, pattern, total, seed, prog in specs:
        pool = (limit_per_gender(load_fleurs(cfg, hf_cache, 2.0, 7.0, split="validation"), MAX_PER_GENDER)
                + limit_per_gender(load_fleurs(cfg, hf_cache, 2.0, 7.0, split="test"), MAX_PER_GENDER))
        embed(pool, ecapa, work)
        clusters = {g: speaker_clusters(pool, g) for g in ("male", "female")}
        for g, cl in clusters.items():
            sizes = [(len(s.pool), round(s.mean_sim, 2)) for s in cl[:4]]
            print(f"  {cfg} validation+test {g}: {sizes}", file=sys.stderr)
        used = fixture_sentence_ids(fixtures / f"clip_30s_{lang}.json")
        counts = [pattern.count(i) for i in range(len(roles))]
        speakers = choose_speakers(clusters, roles, counts, used)
        d = samples_dir / dirname
        d.mkdir(parents=True, exist_ok=True)
        out = d / "source.mp4"
        gt = build_dialog(dirname, lang, cfg, speakers, pattern, total, used, work, out, seed=seed,
                          progression=prog, title=f"ViDub · {title} · FLEURS {cfg} (CC-BY-4.0)",
                          bitrate="192k")
        write_json(d / "sample.json", {"title": title, "source_lang": lang, "duration": ffprobe_duration(out),
                                       "demo_job_id": job_id})
        write_json(d / "ground_truth.json", gt)
        print(f"  {dirname}: {len(gt['utterances'])} câu, {len(speakers)} người nói", file=sys.stderr)
    licenses = Path(__file__).resolve().parent / "LICENSES.md"
    if licenses.is_file():
        shutil.copyfile(licenses, samples_dir / "LICENSES.md")


if __name__ == "__main__":
    sys.exit(main())
