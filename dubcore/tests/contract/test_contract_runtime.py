"""Kiểm thử chung cho mọi adapter, tầng chạy trong tiến trình (cần thư viện của adapter nên chạy trong venv
của adapter; adapter của venv core chạy ở mọi venv): vòng đời load/unload, lỗi có mã, hành vi theo Protocol
của từng khâu, núm thời lượng TTS đo bằng speech_span, tất định theo seed, DurationController mức 1-3, thời
gian nạp và đỉnh VRAM (mục "Kiểm thử chung cho mọi adapter")."""

from __future__ import annotations

import math
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

import contract_support as cs
import numpy as np
import pytest
import soundfile as sf

from dubcore.audio.asr import run_asr
from dubcore.audio.separate import fit_stem
from dubcore.core import jobfile
from dubcore.core.audio_utils import audio_info, estimate_speech_seconds, speech_span
from dubcore.core.interfaces import (
    AdapterError,
    AddressSuggester,
    MixClip,
    MixInput,
    Segment,
    SpeakerTurn,
    Stage,
    StageError,
    TranslateItem,
    TTSRequest,
    VoiceRef,
    stage_error,
)
from dubcore.core.interfaces import DurationControl as DC
from dubcore.translate.address import (
    build_matrix,
    check_address,
    find_terms,
    has_second_person,
    norm,
    other_terms_for,
    suggest_address,
)
from dubcore.translate.api import TranslateContext, build_address_ctx, capabilities_of, speaker_infos
from dubcore.translate.core import call_translate, translate_segments, vi_max_chars
from dubcore.translate.prompts import has_han
from dubcore.tts.duration import DurationController, policy_from_options
from dubcore.tts.vi_normalize import normalize_vi

MB = 1024 * 1024
RELOAD_FLOOR_S = 0.25          # load() lần hai: dưới max(0,25 s, 10 % lần nạp đầu) là không nạp lại
UNLOAD_LEAK_MB = 200           # sau unload, torch.cuda.memory_allocated() về gần mức trước khi load
VRAM_FACTOR = 1.2              # đỉnh NVML không vượt 1,2 × capabilities.vram_gb ở profile gpu12

# ---- văn bản thử của TTS (mục [tts] của Kiểm thử chung) ----
TTS_SHORT = "Ừ."
TTS_LONG = ("Hôm qua tôi đi bộ từ nhà ra chợ để mua rau và thịt, rồi ghé qua tiệm sách cũ ở đầu phố tìm "
            "một cuốn tiểu thuyết mà tôi muốn đọc từ lâu nhưng chưa có dịp, đến tối muộn tôi mới về tới "
            "nhà mình.")
TTS_NUMBERS = "Năm 2024 có 365 ngày, vé tàu giá 150.000 đồng và chuyến đi kéo dài 3 tiếng 15 phút."
TTS_NAMES = "Tôi đã gặp John Smith và Mary Johnson ở New York hôm thứ Ba."
TTS_KNOB = "Sao giờ anh mới tới, tôi đợi anh lâu lắm rồi đấy?"
TTS_TOTAL = "Chúng ta đi thôi nào."
SYLLABLE = re.compile(r"\w+", re.UNICODE)

# ---- câu thử của khâu dịch (ngoài ground truth của hai clip) ----
ZH_ADDRESS_LINES = [   # (id, speaker, addressee, text, giây)
    (101, "SPK_0", "SPK_1", "你怎么现在才来？", 2.68),
    (102, "SPK_1", "SPK_0", "路上堵车了，对不起。", 2.55),
    (103, "SPK_1", "SPK_0", "老张，你别生气了好不好？", 3.0),
    (104, "SPK_0", "SPK_1", "我在这儿等了你一个多小时。", 3.2),
    (105, "SPK_1", "SPK_0", "你听我解释一下好吗？", 2.4),
    (106, "SPK_0", "SPK_1", "你每次都这样说。", 2.2),
]
GLOSSARY = [("老张", "Lão Trương")]
ADDRESS_MATRIX = {   # Nhân vật 2 gọi Lão Trương là "ông", tự xưng "cháu" (mục [Dịch] của Kiểm thử chung)
    "version": 2, "status": "ready", "self_terms": {"SPK_0": "tôi", "SPK_1": "cháu"},
    "cells": [{"from": "SPK_0", "to": "SPK_1", "term": "cậu", "suggested_term": "cậu", "edited": False,
               "line_count": 3},
              {"from": "SPK_0", "to": "all", "term": None, "suggested_term": None, "edited": False,
               "line_count": 0},
              {"from": "SPK_1", "to": "SPK_0", "term": "ông", "suggested_term": "ông", "edited": False,
               "line_count": 3},
              {"from": "SPK_1", "to": "all", "term": None, "suggested_term": None, "edited": False,
               "line_count": 0}],
    "approved_version": 2, "approved_at": cs.APPROVED_AT,
}
ADDRESS_SPEAKERS = {"SPK_0": {"name": "Lão Trương", "gender": "male", "voice_mode": "clone"},
                    "SPK_1": {"name": "Nhân vật 2", "gender": "male", "voice_mode": "clone"}}


# ---- tiện ích ----

def _ignore(_f: float, _m: str | None = None) -> None:
    """ProgressFn không làm gì."""


def _cuda_mb(kind: str = "allocated") -> float | None:
    """torch.cuda.memory_allocated()/max_memory_reserved() theo MB nếu torch đã nạp và có CUDA (không tự
    import torch)."""
    torch = sys.modules.get("torch")
    if torch is None:
        return None
    try:
        if not torch.cuda.is_available():
            return None
        torch.cuda.synchronize()
        value = torch.cuda.memory_allocated() if kind == "allocated" else torch.cuda.max_memory_reserved()
    except Exception:
        return None
    return value / MB


class NvmlSampler:
    """Lấy mẫu mức dùng VRAM toàn GPU mỗi 0,5 giây như runner (pynvml, không có thì nvidia-smi)."""

    def __init__(self, interval: float = 0.5) -> None:
        self.interval = interval
        self.baseline: float | None = None
        self.peak: float | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._index = self._device_index()

    @staticmethod
    def _device_index() -> int:
        visible = (__import__("os").environ.get("CUDA_VISIBLE_DEVICES") or "0").split(",")[0].strip()
        return int(visible) if visible.isdigit() else 0

    def used_mb(self) -> float | None:
        try:
            import pynvml

            pynvml.nvmlInit()
            handle = pynvml.nvmlDeviceGetHandleByIndex(self._index)
            return float(pynvml.nvmlDeviceGetMemoryInfo(handle).used) / MB
        except Exception:
            pass
        exe = shutil.which("nvidia-smi")
        if exe is None:
            return None
        try:
            out = subprocess.run([exe, "--query-gpu=memory.used", "--format=csv,noheader,nounits", "-i",
                                  str(self._index)], capture_output=True, text=True, timeout=10, check=False)
            return float(out.stdout.strip().splitlines()[0])
        except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
            return None

    def _loop(self) -> None:
        while not self._stop.is_set():
            used = self.used_mb()
            if used is not None:
                self.peak = used if self.peak is None else max(self.peak, used)
            self._stop.wait(self.interval)

    def __enter__(self) -> NvmlSampler:
        self.baseline = self.used_mb()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=15)

    @property
    def peak_over_baseline(self) -> float | None:
        if self.baseline is None or self.peak is None:
            return None
        return max(0.0, self.peak - self.baseline)


def _ref_for(case: cs.AdapterCase, adapter: Any, media: cs.ContractMedia) -> VoiceRef | None:
    if not adapter.capabilities.clone:
        return None
    return VoiceRef(wav_path=media.ref_wav, text=media.ref_text, lang=media.ref_lang)


def _bgm(path: Path, seconds: float = 4.0) -> Path:
    import media_builder as mb

    if not path.exists():
        mb.write_wav(path, mb.music_bed(seconds, amp=0.1))
    return path


def exercise(case: cs.AdapterCase, adapter: Any, media: cs.ContractMedia, work: Path) -> None:
    """Một lượt dùng nhỏ theo Protocol của khâu, ngay sau load (kiểm vòng đời và đo VRAM)."""
    prog = cs.ProgressRecorder()
    work.mkdir(parents=True, exist_ok=True)
    st = case.stage
    if st is Stage.EXTRACT:
        res = adapter.extract(media.video, work / "extract", prog)
        assert Path(res.audio_16k).is_file() and Path(res.audio_44k).is_file()
    elif st is Stage.SEPARATE:
        res = adapter.separate(media.speech_44k, work / "separate", prog)
        assert Path(res.vocals).is_file() and Path(res.background).is_file()
    elif st is Stage.ASR:
        res = adapter.transcribe(media.speech_16k, None, prog)
        assert res.segments, "không nhận ra câu nào trong lời nói thật"
    elif st is Stage.ALIGN:
        segs = [Segment(id=1, start=media.speech_start, end=media.speech_end, text=media.speech_text)]
        assert adapter.align(media.speech_16k, segs, media.speech_lang, prog)
    elif st is Stage.DIARIZE:
        adapter.diarize(media.speech_16k, None, None, prog)
    elif st is Stage.TRANSLATE:
        ctx = TranslateContext() if capabilities_of(adapter).uses_context else None
        item = TranslateItem(id=1, text=media.speech_text, max_chars=vi_max_chars(0.0, 5.0))
        out = call_translate(adapter, [item], media.speech_lang, [], ctx, prog)
        assert out and out[0].strip()
    elif st is Stage.TTS:
        out = work / "tts.wav"
        res = adapter.synthesize(TTSRequest(text=TTS_KNOB, out_path=out, ref=_ref_for(case, adapter, media),
                                            seed=1234))
        assert Path(res.wav_path).is_file()
    elif st is Stage.MIX:
        out = adapter.mix(MixInput(background=_bgm(work / "bgm.wav"), clips=[], out_audio=work / "mix.wav"),
                          prog)
        assert Path(out).is_file()
    else:
        raise AssertionError(f"chưa có bài thử cho khâu {st}")


def _report_row(report: list[dict[str, Any]], case: cs.AdapterCase) -> dict[str, Any]:
    for row in report:
        if row["adapter"] == case.key:
            return row
    caps = case.create().capabilities
    row = {"adapter": case.key, "stage": case.stage.value, "venv": case.venv,
           "profile": case.res.profile if case.res else None, "load_s": None, "reload_s": None,
           "nvml_peak_mb": None, "torch_reserved_peak_mb": None, "vram_gb_declared": caps.vram_gb,
           "vram_ratio": None, "needs_gpu": caps.needs_gpu}
    report.append(row)
    return row


# =====================================================================================================
# Mọi adapter
# =====================================================================================================

def test_lifecycle(runtime_case: cs.AdapterCase, contract_media: cs.ContractMedia, work: Path,
                   contract_report: list[dict[str, Any]]) -> None:
    """load() hai lần không nạp lại; unload() rồi load() vẫn chạy; sau unload VRAM về gần mức trước khi load
    (chênh dưới 200 MB); dùng được với with. Ghi thời gian nạp vào báo cáo (system.csv)."""
    case = runtime_case
    adapter = case.create()
    before = _cuda_mb() or 0.0
    t0 = time.monotonic()
    adapter.load()
    load_s = time.monotonic() - t0
    after_load = _cuda_mb()
    t0 = time.monotonic()
    adapter.load()
    reload_s = time.monotonic() - t0
    assert reload_s <= max(RELOAD_FLOOR_S, 0.1 * load_s), \
        f"load() lần hai mất {reload_s:.2f} s (lần đầu {load_s:.2f} s): có vẻ nạp lại model"
    if after_load is not None:
        assert (_cuda_mb() or 0.0) - after_load < 50, "load() lần hai làm tăng VRAM"
    exercise(case, adapter, contract_media, work / "a")
    adapter.unload()
    adapter.unload()                     # gọi unload hai lần không lỗi
    left = _cuda_mb()
    if left is not None:
        assert left - before < UNLOAD_LEAK_MB, f"sau unload còn {left - before:.0f} MB VRAM"
    adapter.load()
    exercise(case, adapter, contract_media, work / "b")
    adapter.unload()
    with adapter as same:
        assert same is adapter
        exercise(case, adapter, contract_media, work / "c")
    row = _report_row(contract_report, case)
    row.update(load_s=round(load_s, 3), reload_s=round(reload_s, 4))


CHECKPOINT_SUFFIXES = (".pt", ".pth", ".ckpt", ".bin", ".safetensors", ".gguf", ".json", ".yaml", ".model")


@pytest.mark.model_only
@pytest.mark.parametrize("kind", ["thieu", "hong"], ids=["thieu_checkpoint", "checkpoint_hong"])
def test_bad_checkpoint_is_model_load_failed(kind: str, runtime_case: cs.AdapterCase,
                                             contract_env: cs.ContractEnv, work: Path) -> None:
    """Đường dẫn model trỏ vào chỗ không có, hoặc file checkpoint hỏng (sai định dạng, sai kích thước): load()
    báo MODEL_LOAD_FAILED nhờ wrap_load, không có Exception trần."""
    case = runtime_case
    params = case.params
    paths = set(cs.model_paths({"params": params}, contract_env.models_dir))
    if kind == "hong":
        paths = {p for p in paths if Path(p).suffix.lower() in CHECKPOINT_SUFFIXES}
    if not paths:
        what = "model" if kind == "thieu" else "file checkpoint"
        pytest.skip(f"{case.key} không có tham số trỏ tới {what}")
    ghost = work / "model_gia"

    def swap(obj: Any) -> Any:
        if isinstance(obj, dict):
            return {k: swap(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [swap(v) for v in obj]
        if isinstance(obj, str) and obj in paths:
            target = ghost / Path(obj).name
            if kind == "hong":   # file rác cùng tên: nạp phải lỗi định dạng hoặc size mismatch
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(b"\x00\x13khong phai checkpoint\xff" * 64)
            return str(target)
        return obj

    with pytest.raises(AdapterError) as ei:
        adapter = case.create(swap(params))
        try:
            adapter.load()
        finally:
            adapter.unload()
    assert ei.value.code == "MODEL_LOAD_FAILED", f"{ei.value.code}: {ei.value}"


def _expect_language_error(call: Callable[[], Any]) -> None:
    """Ngôn ngữ không có trong capabilities.languages báo LANGUAGE_NOT_SUPPORTED (lỗi có mã, không trần)."""
    with pytest.raises(AdapterError) as ei:
        call()
    assert ei.value.code == "LANGUAGE_NOT_SUPPORTED", f"{ei.value.code}: {ei.value}"


FOREIGN = "fr"


def test_asr_unsupported_language_has_code(asr_case: cs.AdapterCase, adapter_pool: Any,
                                           contract_media: cs.ContractMedia) -> None:
    adapter = adapter_pool.get(asr_case)
    assert FOREIGN not in adapter.capabilities.languages
    _expect_language_error(lambda: adapter.transcribe(contract_media.speech_16k, FOREIGN, _ignore))


def test_align_unsupported_language_has_code(align_case: cs.AdapterCase, adapter_pool: Any,
                                             contract_media: cs.ContractMedia) -> None:
    adapter = adapter_pool.get(align_case)
    m = contract_media
    segs = [Segment(id=1, start=m.speech_start, end=m.speech_end, text=m.speech_text)]
    _expect_language_error(lambda: adapter.align(m.speech_16k, segs, FOREIGN, _ignore))


def test_translate_unsupported_language_has_code(translate_case: cs.AdapterCase, adapter_pool: Any) -> None:
    adapter = adapter_pool.get(translate_case)
    ctx = TranslateContext() if capabilities_of(adapter).uses_context else None
    item = TranslateItem(id=1, text="Bonjour à tous.", max_chars=40)
    _expect_language_error(lambda: call_translate(adapter, [item], FOREIGN, [], ctx))


def test_tts_unsupported_language_has_code(tts_case: cs.AdapterCase, adapter_pool: Any,
                                           contract_media: cs.ContractMedia, work: Path) -> None:
    adapter = adapter_pool.get(tts_case)
    req = TTSRequest(text=TTS_KNOB, out_path=work / "fr.wav", lang=FOREIGN,
                     ref=_ref_for(tts_case, adapter, contract_media), seed=1)
    _expect_language_error(lambda: adapter.synthesize(req))


@pytest.mark.model_only
def test_vram_within_declared(runtime_case: cs.AdapterCase, contract_media: cs.ContractMedia, work: Path,
                              contract_report: list[dict[str, Any]]) -> None:
    """Đỉnh VRAM (NVML toàn GPU trừ mức nền) khi chạy fixture không vượt 1,2 × vram_gb ở profile gpu12; ghi
    kèm torch.cuda.max_memory_reserved() làm số dự phòng (system.csv)."""
    case = runtime_case
    caps = case.create().capabilities
    if not caps.needs_gpu:
        pytest.skip(f"{case.key} chạy CPU (needs_gpu=False)")
    if not cs.cuda_available():
        pytest.skip("không có CUDA")
    torch = sys.modules.get("torch")
    if torch is not None:
        torch.cuda.reset_peak_memory_stats()
    sampler = NvmlSampler()
    with sampler:
        adapter = case.create()
        adapter.load()
        try:
            exercise(case, adapter, contract_media, work)
        finally:
            reserved = _cuda_mb("reserved")
            adapter.unload()
    peak = sampler.peak_over_baseline
    row = _report_row(contract_report, case)
    row.update(nvml_peak_mb=None if peak is None else round(peak), torch_reserved_peak_mb=None
               if reserved is None else round(reserved))
    budget_mb = VRAM_FACTOR * caps.vram_gb * 1024
    if peak is not None:
        row["vram_ratio"] = round(peak / (caps.vram_gb * 1024), 3)
    if case.res is not None and case.res.profile == "gpu12" and peak is not None:
        assert peak <= budget_mb, f"đỉnh VRAM {peak:.0f} MB > 1,2 × {caps.vram_gb} GB ({budget_mb:.0f} MB)"


# =====================================================================================================
# extract
# =====================================================================================================

def test_extract_video_and_audio_only(extract_case: cs.AdapterCase, adapter_pool: Any,
                                      contract_media: cs.ContractMedia, work: Path) -> None:
    """source_16k.wav mono 16 kHz và source_44k.wav 44,1 kHz dài bằng đầu vào ±10 ms; có hình thì có
    thumbnail và has_video=true; chỉ có tiếng thì has_video=false, không có thumbnail; file hỏng
    FFMPEG_FAILED."""
    adapter = adapter_pool.get(extract_case)
    for media, video in ((contract_media.video, True), (contract_media.audio_only, False)):
        out = work / media.stem
        prog = cs.ProgressRecorder()
        res = adapter.extract(media, out, prog)
        want = float(cs.ffprobe(media)["format"]["duration"])
        a16, a44 = sf.info(str(res.audio_16k)), sf.info(str(res.audio_44k))
        assert (a16.samplerate, a16.channels) == (16_000, 1)
        assert a44.samplerate == 44_100 and a44.channels in (1, 2)
        assert abs(a16.frames / a16.samplerate - want) <= 0.010, (a16.frames / a16.samplerate, want)
        assert abs(a44.frames / a44.samplerate - want) <= 0.010, (a44.frames / a44.samplerate, want)
        assert abs(res.duration - want) <= 0.010
        assert res.has_video is video
        if video:
            assert res.thumbnail is not None and Path(res.thumbnail).stat().st_size > 0
        else:
            assert res.thumbnail is None
        assert prog.calls, "khâu extract không báo tiến độ"
    bad = work / "hong.mp4"
    bad.write_bytes(b"\x00" * 4096)
    with pytest.raises(AdapterError) as ei:
        adapter.extract(bad, work / "hong", _ignore)
    assert ei.value.code == "FFMPEG_FAILED"


# =====================================================================================================
# separate
# =====================================================================================================

def test_separate_stems(separate_case: cs.AdapterCase, adapter_pool: Any, contract_media: cs.ContractMedia,
                        work: Path) -> None:
    """vocals và bgm dài bằng đầu vào ±10 ms; sau khi khâu đưa về stems chuẩn (44,1 kHz stereo) thì
    vocals + bgm xấp xỉ bản gốc (SNR tái tạo > 20 dB)."""
    adapter = adapter_pool.get(separate_case)
    src = contract_media.speech_44k
    info = audio_info(src)
    res = adapter.separate(src, work / "stems", cs.ProgressRecorder())
    fitted = []
    for got, name in ((Path(res.vocals), "vocals"), (Path(res.background), "bgm")):
        raw = audio_info(got)
        assert abs(raw.duration - info.duration) <= 0.010, f"{name}: {raw.duration} so với {info.duration}"
        fitted.append(fit_stem(got, work / f"{name}.wav", info.frames))
    vocals, _ = sf.read(str(fitted[0]), dtype="float64", always_2d=True)
    bgm, _ = sf.read(str(fitted[1]), dtype="float64", always_2d=True)
    ref, _ = sf.read(str(src), dtype="float64", always_2d=True)
    for path in fitted:
        assert (audio_info(path).samplerate, audio_info(path).channels) == (44_100, 2)
    err = ref - (vocals + bgm)
    snr = 10 * math.log10(float(np.sum(ref ** 2)) / max(float(np.sum(err ** 2)), 1e-20))
    assert snr > 20.0, f"SNR tái tạo {snr:.1f} dB"


# =====================================================================================================
# asr, align
# =====================================================================================================

def _check_asr_segments(out: dict[str, Any], duration: float) -> None:
    segs = out["segments"]
    assert segs, "không có câu nào"
    assert [s["start"] for s in segs] == sorted(s["start"] for s in segs)
    assert [s["id"] for s in segs] == list(range(1, len(segs) + 1))
    for s in segs:
        assert 0.0 <= s["start"] < s["end"] <= duration + 0.01, s
        assert s["text"].strip()
        conf = s.get("asr_confidence")
        assert conf is None or 0.0 <= conf <= 1.0
        for w in s.get("words") or []:
            assert s["start"] - 0.02 <= w["start"] <= w["end"] <= s["end"] + 0.02, (w, s["start"], s["end"])
    assert out["language"] in ("en", "zh")


def test_asr_transcribe(asr_case: cs.AdapterCase, adapter_pool: Any,
                        contract_media: cs.ContractMedia) -> None:
    """Câu sắp theo start, start < end, nằm trong độ dài audio, từ nằm trong câu, language thuộc {en, zh}."""
    case = asr_case
    adapter = adapter_pool.get(case)
    res = adapter.transcribe(contract_media.speech_16k, None, cs.ProgressRecorder())
    assert res.language and 0.0 <= float(res.language_prob) <= 1.0
    out = run_asr(adapter, None, str(contract_media.speech_16k), "auto", cs.ProgressRecorder())
    _check_asr_segments(out, audio_info(contract_media.speech_16k).duration)
    if not case.is_mock:
        assert out["language"] == contract_media.speech_lang
    forced = run_asr(adapter, None, str(contract_media.speech_16k), contract_media.speech_lang)
    assert forced["language"] == contract_media.speech_lang


def test_asr_no_speech_is_code_12(asr_case: cs.AdapterCase, adapter_pool: Any,
                                  contract_media: cs.ContractMedia) -> None:
    """Clip lặng (và clip chỉ có nhạc với adapter thật) báo NO_SPEECH_DETECTED, mã thoát 12."""
    case = asr_case
    adapter = adapter_pool.get(case)
    clips = [contract_media.silence_16k]
    if cs.hints_for(case).hears_music:
        clips.append(contract_media.music_16k)
    for clip in clips:
        with pytest.raises(StageError) as ei:
            run_asr(adapter, None, str(clip), "auto")
        error, code = stage_error("asr", ei.value)
        assert (error["code"], code) == ("NO_SPEECH_DETECTED", 12), (clip.name, error)


def test_asr_foreign_language_is_code_13(asr_case: cs.AdapterCase, adapter_pool: Any,
                                         contract_media: cs.ContractMedia) -> None:
    """Clip tiếng nước ngoài (tiếng Nhật thay tiếng Pháp, xem tests/fixtures/media/LICENSES.md) với
    source_lang=auto báo LANGUAGE_NOT_SUPPORTED, mã thoát 13, kèm detected_lang."""
    case = asr_case
    hints = cs.hints_for(case)
    if hints.foreign_params is not None:   # adapter giả: "nhận ra" tiếng Nhật bằng tham số giả lập
        adapter = case.create({**case.params, **dict(hints.foreign_params)})
        clip = contract_media.speech_16k
    else:
        adapter = adapter_pool.get(case)
        clip = contract_media.foreign_16k
    with pytest.raises(StageError) as ei:
        run_asr(adapter, None, str(clip), "auto")
    error, code = stage_error("asr", ei.value)
    assert (error["code"], code) == ("LANGUAGE_NOT_SUPPORTED", 13), error
    assert error["details"]["detected_lang"] not in ("en", "zh") and error["details"]["detected_lang"]


def test_align_words_inside_segments(align_case: cs.AdapterCase, adapter_pool: Any,
                                     contract_media: cs.ContractMedia) -> None:
    """Mỗi câu giữ nguyên mốc, có words; mỗi word nằm trong câu chứa nó, theo thứ tự thời gian."""
    adapter = adapter_pool.get(align_case)
    m = contract_media
    half = round((m.speech_start + m.speech_end) / 2, 2)
    text_words = m.speech_text.split() if m.speech_lang == "en" else list(m.speech_text)
    cut = max(1, len(text_words) // 2)
    joiner = " " if m.speech_lang == "en" else ""
    segs = [Segment(id=1, start=m.speech_start, end=half, text=joiner.join(text_words[:cut])),
            Segment(id=2, start=half, end=m.speech_end, text=joiner.join(text_words[cut:]))]
    out = adapter.align(m.speech_16k, segs, m.speech_lang, cs.ProgressRecorder())
    assert len(out) == len(segs)
    for seg in out:
        assert seg.words, f"câu {seg.id} không có words"
        starts = [w.start for w in seg.words]
        assert starts == sorted(starts)
        for w in seg.words:
            assert seg.start - 0.02 <= w.start <= w.end <= seg.end + 0.02, (w, seg.start, seg.end)


# =====================================================================================================
# diarize
# =====================================================================================================

def test_diarize_turns(diarize_case: cs.AdapterCase, adapter_pool: Any, job_min: cs.JobMin) -> None:
    """Lượt nói có start < end trong độ dài audio, nhãn là chuỗi; chế độ exclusive thì không chồng nhau;
    max_speakers=1 thì chỉ còn một nhãn."""
    case = diarize_case
    adapter = adapter_pool.get(case)
    vocals = job_min.snapshots["diarize"] / jobfile.VOCALS
    duration = audio_info(vocals).duration
    turns: list[SpeakerTurn] = adapter.diarize(vocals, None, None, cs.ProgressRecorder())
    assert turns, "không có lượt nói nào trong clip có hai người nói"
    for t in turns:
        assert isinstance(t.label, str) and t.label
        assert 0.0 <= t.start < t.end <= duration + 0.05, t
    if case.params.get("exclusive", True):
        ordered = sorted(turns, key=lambda t: t.start)
        for a, b in zip(ordered, ordered[1:]):
            assert b.start >= a.end - 0.01, f"lượt chồng nhau ở chế độ exclusive: {a} / {b}"
    one = adapter.diarize(vocals, None, 1, _ignore)
    assert len({t.label for t in one}) <= 1


# =====================================================================================================
# translate
# =====================================================================================================

def _truth_items(lang: str, start_id: int) -> list[TranslateItem]:
    items = []
    for k, u in enumerate(cs.clip_truth(lang)["utterances"]):
        items.append(TranslateItem(id=start_id + k, text=str(u["text"]),
                                   max_chars=vi_max_chars(float(u["start"]), float(u["end"]))))
    return items


def test_translate_generic(translate_case: cs.AdapterCase, adapter_pool: Any) -> None:
    """Số câu ra bằng số câu vào, đúng thứ tự; không câu rỗng; không còn chữ Hán; giữ thuật ngữ glossary;
    adapter respects_max_chars=True thì ít nhất 90 % câu có len(vi) <= vi_max_chars × 1,2."""
    adapter = adapter_pool.get(translate_case)
    caps = capabilities_of(adapter)
    zh_extra = [TranslateItem(id=100 + i, text=t, max_chars=vi_max_chars(0, d))
                for i, (_, _, _, t, d) in enumerate(ZH_ADDRESS_LINES)]
    for lang, items in (("zh", _truth_items("zh", 1) + zh_extra), ("en", _truth_items("en", 1))):
        ctx = TranslateContext() if caps.uses_context else None
        glossary = GLOSSARY if lang == "zh" else []
        out = call_translate(adapter, items, lang, glossary, ctx, cs.ProgressRecorder())
        assert len(out) == len(items)
        assert all(v.strip() for v in out), out
        assert not [v for v in out if has_han(v)], "bản dịch còn chữ Hán"
        if lang == "zh":
            with_name = [v for it, v in zip(items, out) if "老张" in it.text]
            assert with_name and all("Lão Trương" in v for v in with_name), with_name
        if caps.respects_max_chars:     # adapter không nhận giới hạn ký tự (nllb200) thì khâu rút gọn lo
            fits = sum(len(v) <= it.max_chars * 1.2 for it, v in zip(items, out))
            assert fits >= 0.9 * len(items), f"chỉ {fits}/{len(items)} câu vừa vi_max_chars × 1,2"


def _address_job() -> dict[str, Any]:
    segs = []
    for sid, spk, to, text, dur in ZH_ADDRESS_LINES:
        start = float(sid - 100) * 4.0
        segs.append({"id": sid, "start": start, "end": round(start + dur, 2), "text": text, "speaker": spk,
                     "addressee": to})
    return {"video": "input/source.mp4", "source_lang": "zh", "speakers": ADDRESS_SPEAKERS,
            "address_matrix": ADDRESS_MATRIX, "segments": segs}


def test_translate_follows_address_matrix(translate_case: cs.AdapterCase, adapter_pool: Any) -> None:
    """Adapter uses_address=True: câu có ngôi thứ hai dùng đúng từ gọi của ma trận (Nhân vật 2 gọi Lão Trương
    là "ông"); hậu kiểm của translate_segments gắn address_mismatch đúng cho câu lệch. Adapter
    uses_address=False vẫn dịch được, không lỗi."""
    adapter = adapter_pool.get(translate_case)
    job = _address_job()
    address = build_address_ctx(job)
    other = other_terms_for(job["address_matrix"])
    glossary = [{"src": src, "vi": vi} for src, vi in GLOSSARY]
    results = translate_segments(adapter, job["segments"], "zh", address, glossary,
                                 names={k: v["name"] for k, v in ADDRESS_SPEAKERS.items()},
                                 speakers=speaker_infos(job), other_terms=other)
    assert [r["id"] for r in results] == [s["id"] for s in job["segments"]]
    by_id = {s["id"]: s for s in job["segments"]}
    for r in results:
        src = by_id[r["id"]]["text"]
        assert bool(r.get("address_mismatch", False)) == check_address(src, r["vi"], address[r["id"]], other,
                                                                       "zh"), r
    if not capabilities_of(adapter).uses_address:
        pytest.skip("adapter không dùng ngữ cảnh xưng hô (uses_address=False): chỉ kiểm hậu kiểm")
    second = [r for r in results if has_second_person(by_id[r["id"]]["text"], "zh")]
    ok = [r for r in second
          if not check_address(by_id[r["id"]]["text"], r["vi"], address[r["id"]], other, "zh")]
    assert len(ok) >= 0.8 * len(second), f"chỉ {len(ok)}/{len(second)} câu dùng đúng từ gọi: {second}"


def test_translate_prompt_carries_address(translate_case: cs.AdapterCase, adapter_pool: Any,
                                          monkeypatch: pytest.MonkeyPatch) -> None:
    """Adapter LLM (có chat) có uses_address=True: prompt ghi người nói, người nghe, từ gọi, từ tự xưng."""
    adapter = adapter_pool.get(translate_case)
    if not callable(getattr(adapter, "chat", None)):
        pytest.skip("adapter không dựng prompt chat")
    if not capabilities_of(adapter).uses_address:
        pytest.skip("uses_address=False")
    seen: list[str] = []
    original = adapter.chat

    def spy(messages: list[dict[str, str]], **kw: Any) -> str:
        seen.extend(str(m.get("content", "")) for m in messages)
        return str(original(messages, **kw))

    monkeypatch.setattr(adapter, "chat", spy)
    item = TranslateItem(id=103, text="老张，你别生气了好不好？", max_chars=51, speaker="SPK_1",
                         addressee="SPK_0", address_term="ông", self_term="cháu")
    call_translate(adapter, [item], "zh", GLOSSARY,
                   TranslateContext(names={"SPK_0": "Lão Trương", "SPK_1": "Nhân vật 2"}))
    want = "Người nói: Nhân vật 2 (tự xưng: cháu). Người nghe: Lão Trương (gọi là: ông)"
    assert any(want in text for text in seen), f"prompt không có dòng xưng hô: {seen[:2]}"


def test_address_suggester(translate_case: cs.AdapterCase, adapter_pool: Any) -> None:
    """AddressSuggester (qwen25_hf, qwen25_gguf, mock): suggest_address cho người nghe của mọi câu, quan hệ
    hợp lệ, ma trận đủ mọi cặp và hợp lệ theo job.schema.json; shorten trả câu không dài hơn, giữ từ gọi."""
    adapter = adapter_pool.get(translate_case)
    if not isinstance(adapter, AddressSuggester):
        pytest.skip("adapter không cài AddressSuggester (ví dụ nllb200): address_suggest dùng adapter "
                    "mặc định")
    job = _address_job()
    segments = [{k: v for k, v in s.items() if k != "addressee"} for s in job["segments"]]
    sugg = suggest_address(adapter, segments, ADDRESS_SPEAKERS, "zh", progress=cs.ProgressRecorder())
    labels = set(ADDRESS_SPEAKERS)
    assert set(sugg["addressee"]) == {s["id"] for s in segments}
    for s in segments:
        assert sugg["addressee"][s["id"]] in (labels | {"all"}) - {s["speaker"]}
    for lab in labels:
        rel = sugg["relation"][lab]
        assert rel.get("age_group") in ("older", "younger", "peer", None)
        assert rel.get("gender") in ("male", "female", None)
        assert rel.get("role") in ("superior", "subordinate", "peer", None)
    pairs = {(c["from"], c["to"]) for c in sugg["cells"]}
    assert pairs == {(a, b) for a in labels for b in (labels | {"all"}) - {a}}
    job["address_matrix"] = build_matrix(sugg)
    jobfile.validate_job(job)
    # shorten giữ từ gọi, không dài hơn
    long_vi = ("Ông ơi, cháu xin ông đừng giận cháu nữa mà, cháu thật sự không cố ý làm ông phải chờ lâu "
               "như vậy đâu.")
    item = TranslateItem(id=103, text="老张，你别生气了好不好？", max_chars=40, speaker="SPK_1",
                         addressee="SPK_0", address_term="ông", self_term="cháu")
    if capabilities_of(adapter).uses_context:
        out = adapter.shorten([item], [long_vi], _ignore, context=TranslateContext(glossary=list(GLOSSARY)))
    else:
        out = adapter.shorten([item], [long_vi], _ignore)
    assert len(out) == 1 and out[0].strip() and len(out[0]) <= len(long_vi)
    if out[0] != long_vi:
        assert norm("ông") in find_terms(out[0], {"ông"}), f"rút gọn mất từ gọi: {out[0]!r}"


# =====================================================================================================
# tts
# =====================================================================================================

def _syllables(text: str) -> int:
    return len(SYLLABLE.findall(normalize_vi(text)))


def _say(adapter: Any, case: cs.AdapterCase, media: cs.ContractMedia, out: Path, text: str, **kw: Any) -> Any:
    req = TTSRequest(text=normalize_vi(text), out_path=out, ref=kw.pop("ref", _ref_for(case, adapter, media)),
                     seed=kw.pop("seed", 1234), **kw)
    return adapter.synthesize(req)


def test_tts_wav_format_and_edges(tts_case: cs.AdapterCase, adapter_pool: Any,
                                  contract_media: cs.ContractMedia, work: Path) -> None:
    """WAV mono PCM16 đúng sample_rate đã khai; không NaN, đỉnh <= 1,0; lặng đầu và cuối của file adapter tự
    ghi không quá 0,3 s; sau DurationController (trim_silence) còn khoảng 50 ms mỗi bên."""
    case = tts_case
    adapter = adapter_pool.get(case)
    caps = adapter.capabilities
    res = _say(adapter, case, contract_media, work / "raw.wav", TTS_KNOB)
    raw = cs.wav_props(res.wav_path)
    assert (raw.samplerate, raw.channels, raw.subtype) == (caps.sample_rate, 1, "PCM_16"), raw
    assert raw.finite and raw.peak <= 1.0
    assert raw.lead_s <= 0.3 and raw.tail_s <= 0.3, f"lặng đầu {raw.lead_s:.2f} s, cuối {raw.tail_s:.2f} s"
    ctrl = DurationController(adapter, policy_from_options(case.res.block if case.res else {}, {}))
    free = ctrl.synthesize(TTSRequest(text=normalize_vi(TTS_KNOB), out_path=work / "trim.wav",
                                      ref=_ref_for(case, adapter, contract_media), seed=1234), None)
    trimmed = cs.wav_props(free.wav_path)
    for edge_raw, edge in ((raw.lead_s, trimmed.lead_s), (raw.tail_s, trimmed.tail_s)):
        assert edge <= 0.07, f"sau trim_silence còn {edge:.3f} s lặng"
        assert edge >= min(edge_raw, 0.05) - 0.02, f"trim_silence cắt lẹm vào lời ({edge:.3f} s)"
    assert free.duration == pytest.approx(trimmed.span_s, abs=0.011)
    assert free.strategy == "none" and free.meta.get("too_long") is False


@pytest.mark.parametrize("text", [TTS_SHORT, TTS_LONG, TTS_NUMBERS, TTS_NAMES],
                         ids=["u", "200_ky_tu", "co_so", "ten_rieng"])
def test_tts_length_is_reasonable(tts_case: cs.AdapterCase, adapter_pool: Any,
                                  contract_media: cs.ContractMedia, work: Path, text: str) -> None:
    """Độ dài hợp lý (0,1 đến 0,6 s mỗi âm tiết) với câu rất ngắn, câu 200 ký tự, câu có số, câu có tên riêng
    tiếng Anh; "Ừ." dài dưới 1,0 s."""
    case = tts_case
    adapter = adapter_pool.get(case)
    if text == TTS_LONG:
        assert 190 <= len(text) <= 210
    res = _say(adapter, case, contract_media, work / "line.wav", text)
    span = speech_span(res.wav_path)
    n = _syllables(text)
    if n < 3:
        assert 0.1 <= span < 1.0, f"{text!r}: {span:.2f} s"
    else:
        rate = span / n
        assert 0.1 <= rate <= 0.6, f"{text!r}: {span:.2f} s cho {n} âm tiết ({rate:.2f} s/âm tiết)"


def test_tts_ref_text_and_clone(tts_case: cs.AdapterCase, adapter_pool: Any, contract_media: cs.ContractMedia,
                                work: Path) -> None:
    """needs_ref_text=True mà ref.text rỗng thì REF_TEXT_REQUIRED (không tự chạy ASR); clone=False thì bỏ qua
    ref và vẫn chạy bình thường."""
    case = tts_case
    adapter = adapter_pool.get(case)
    caps = adapter.capabilities
    ref = VoiceRef(wav_path=contract_media.ref_wav, text="", lang=contract_media.ref_lang)
    if caps.needs_ref_text:
        with pytest.raises(AdapterError) as ei:
            _say(adapter, case, contract_media, work / "noref.wav", TTS_KNOB, ref=ref)
        assert ei.value.code == "REF_TEXT_REQUIRED"
        error, code = stage_error("tts", ei.value)
        assert (error["code"], code) == ("TTS_FAILED", 15)
        assert error["details"]["adapter_code"] == "REF_TEXT_REQUIRED"
    elif not caps.clone:
        res = _say(adapter, case, contract_media, work / "ignored.wav", TTS_KNOB,
                   ref=VoiceRef(wav_path=contract_media.ref_wav, text=contract_media.ref_text, lang="en"))
        assert Path(res.wav_path).is_file() and speech_span(res.wav_path) > 0.3
    else:
        res = _say(adapter, case, contract_media, work / "clone.wav", TTS_KNOB, ref=ref)   # ref.text tuỳ chọn
        assert Path(res.wav_path).is_file()


def _fits_total(raw: cs.WavProps, target: float, tol: float) -> bool:
    """Núm thời lượng trung thực: phần có tiếng không dài hơn đích, và file (hoặc phần có tiếng) dài đúng
    đích trong dung sai. Adapter đặt tổng độ dài file (F5-TTS) hay độ dài phần có tiếng đều hợp lệ
    (docs/adr/0191)."""
    on_target = abs(raw.duration - target) <= tol or abs(raw.span_s - target) <= tol
    return raw.span_s <= target + tol and on_target


def test_tts_declared_knobs_work(tts_case: cs.AdapterCase, adapter_pool: Any,
                                 contract_media: cs.ContractMedia, work: Path) -> None:
    """SPEED 1,25 ngắn hơn ít nhất 12 % so với 1,0; TOTAL_DURATION 3,0 s ra 3,0 ± (0,05 + 0,011 × số đoạn) s;
    TOKENS lệch không quá 10 %; control không khai báo thì DURATION_CONTROL_UNSUPPORTED; "Ừ." với NONE hoặc
    SPEED dài dưới 1,0 s."""
    case = tts_case
    adapter = adapter_pool.get(case)
    controls = set(adapter.capabilities.duration_controls)
    short = _say(adapter, case, contract_media, work / "u_none.wav", TTS_SHORT)
    assert speech_span(short.wav_path) < 1.0
    if DC.SPEED in controls:
        base = speech_span(_say(adapter, case, contract_media, work / "s10.wav", TTS_KNOB, control=DC.SPEED,
                                speed=1.0).wav_path)
        fast = speech_span(_say(adapter, case, contract_media, work / "s125.wav", TTS_KNOB, control=DC.SPEED,
                                speed=1.25).wav_path)
        assert fast <= 0.88 * base, f"speed 1,25: {fast:.2f} s so với {base:.2f} s"
        u = _say(adapter, case, contract_media, work / "u_speed.wav", TTS_SHORT, control=DC.SPEED, speed=1.0)
        assert speech_span(u.wav_path) < 1.0
    if DC.TOTAL_DURATION in controls:
        res = _say(adapter, case, contract_media, work / "t3.wav", TTS_TOTAL, control=DC.TOTAL_DURATION,
                   target_duration=3.0)
        chunks = int(res.meta.get("n_chunks", 1) or 1)
        tol = 0.05 + (0.011 * chunks if chunks > 1 else 0.0)
        raw = cs.wav_props(res.wav_path)
        assert _fits_total(raw, 3.0, tol), \
            f"total_duration 3,0: file {raw.duration:.3f} s, lời {raw.span_s:.3f} s"
    if DC.TOKENS in controls:
        res = _say(adapter, case, contract_media, work / "tok.wav", TTS_KNOB, control=DC.TOKENS,
                   target_duration=3.0)
        raw = cs.wav_props(res.wav_path)
        assert _fits_total(raw, 3.0, 0.1 * 3.0), \
            f"tokens 3,0 s: file {raw.duration:.3f} s, lời {raw.span_s:.3f} s"
    for control in set(DC) - controls:
        with pytest.raises(AdapterError) as ei:
            _say(adapter, case, contract_media, work / f"no_{control.value}.wav", TTS_KNOB, control=control,
                 speed=1.1, target_duration=2.0)
        assert ei.value.code == "DURATION_CONTROL_UNSUPPORTED", control


def test_tts_seed_is_deterministic(tts_case: cs.AdapterCase, adapter_pool: Any,
                                   contract_media: cs.ContractMedia, work: Path) -> None:
    """seed_deterministic=True: cùng seed cho cùng thời lượng (±1 khung)."""
    case = tts_case
    adapter = adapter_pool.get(case)
    if not adapter.capabilities.seed_deterministic:
        pytest.skip("adapter khai seed_deterministic=False")
    a = cs.wav_props(_say(adapter, case, contract_media, work / "a.wav", TTS_KNOB, seed=42).wav_path)
    b = cs.wav_props(_say(adapter, case, contract_media, work / "b.wav", TTS_KNOB, seed=42).wav_path)
    frame = math.ceil(0.011 * a.samplerate)   # một khung 256 mẫu ở 24 kHz
    assert abs(a.frames - b.frames) <= frame and abs(a.span_s - b.span_s) <= 0.011


def test_tts_duration_controller_modes(tts_case: cs.AdapterCase, adapter_pool: Any,
                                       contract_media: cs.ContractMedia, work: Path) -> None:
    """DurationController chạy hết mức 1, 2, 3: ghi meta.fit_error, meta.total_speedup <= max_total_speedup,
    meta.too_long khi câu vẫn dài hơn khe; không làm chậm câu ngắn; duration_factor 1,25 cho speed 0,8."""
    case = tts_case
    adapter = adapter_pool.get(case)
    caps = adapter.capabilities
    policy = policy_from_options(case.res.block if case.res else {}, {})
    ctrl = DurationController(adapter, policy, estimate=lambda t: estimate_speech_seconds(
        t, policy.sec_per_syllable, normalize=normalize_vi))
    ref = _ref_for(case, adapter, contract_media)
    text = normalize_vi(TTS_KNOB)
    natural = ctrl.synthesize(TTSRequest(text=text, out_path=work / "nat.wav", ref=ref, seed=1234),
                              None).duration
    has_native = bool(caps.duration_controls & {DC.TOTAL_DURATION, DC.TOKENS})
    fallback = "regenerate" if DC.SPEED in caps.duration_controls else "post_stretch"
    budget = policy.max_total_speedup + 1e-9
    for mode in (1, 2, 3):
        # mức 1: regenerate (có SPEED) hoặc post_stretch; mức 2, 3: native nếu có núm tự khớp (mức 3 không có
        # embedding thì tự hạ về mức 2)
        expect = fallback if mode == 1 or not has_native else "native"
        slot = round(natural * 0.92, 2)
        fit = ctrl.synthesize(TTSRequest(text=text, out_path=work / f"fit{mode}.wav", ref=ref, seed=1234),
                              slot, duration_mode=mode)
        assert fit.strategy == expect, (mode, fit.strategy)
        assert "fit_error" in fit.meta and fit.meta["total_speedup"] <= budget
        assert fit.duration <= slot * (1 + policy.tolerance) + 0.02 and fit.meta["too_long"] is False, \
            (mode, fit.duration, slot)
        tight = ctrl.synthesize(TTSRequest(text=text, out_path=work / f"tight{mode}.wav", ref=ref, seed=1234),
                                round(natural / 2, 2), duration_mode=mode)
        assert tight.meta["too_long"] is True and tight.meta["total_speedup"] <= budget
        roomy = ctrl.synthesize(TTSRequest(text=text, out_path=work / f"roomy{mode}.wav", ref=ref, seed=1234),
                                round(natural * 1.6, 2), duration_mode=mode)
        assert roomy.meta["total_speedup"] == pytest.approx(1.0), "câu ngắn hơn khe bị nén"
        assert roomy.meta["too_long"] is False and roomy.duration <= natural * 1.6
    manual = ctrl.synthesize(TTSRequest(text=text, out_path=work / "factor.wav", ref=ref, seed=1234), natural,
                             duration_mode=1, duration_factor=1.25)
    assert manual.meta["duration_factor"] == 1.25
    if DC.SPEED in caps.duration_controls and caps.speed_range and caps.speed_range[0] <= 0.8:
        assert manual.control is DC.SPEED and manual.speed == pytest.approx(0.8)
    else:
        assert manual.meta.get("stretch") == pytest.approx(0.8)


# =====================================================================================================
# mix
# =====================================================================================================

def _tone(path: Path, seconds: float, freq: float, sr: int = 24_000, pad: float = 0.05) -> Path:
    t = np.arange(int(seconds * sr)) / sr
    x = 0.4 * np.sin(2 * np.pi * freq * t)
    ramp = np.minimum(1.0, np.minimum(t, t[::-1]) / 0.01)
    silence = np.zeros(int(pad * sr))
    sf.write(str(path), np.concatenate([silence, x * ramp, silence]).astype(np.float32), sr, subtype="PCM_16")
    return path


def test_mix_overlapping_lines_are_layered(mix_case: cs.AdapterCase, adapter_pool: Any, work: Path) -> None:
    """Hai câu nói chồng được trộn chồng (amix), không ép tuần tự; câu ngắn hơn khe không bị kéo dài; độ to
    tích hợp -16 ± 1 LUFS theo params.loudnorm_i; không clip (true peak <= -1 dBTP)."""
    case = mix_case
    adapter = adapter_pool.get(case)
    sr = 44_100
    duration = 8.0
    bgm = work / "silent_bgm.wav"
    sf.write(str(bgm), np.zeros((int(duration * sr), 2), np.float32), sr, subtype="PCM_16")
    a = _tone(work / "a.wav", 2.0, 300.0)
    b = _tone(work / "b.wav", 2.0, 520.0)
    clips = [MixClip(wav_path=a, start=2.0, target_duration=2.2), MixClip(wav_path=b, start=3.0,
                                                                          target_duration=2.2)]
    out = work / "mix.wav"
    target = float(case.params.get("loudnorm_i", -16.0))
    adapter.mix(MixInput(background=bgm, clips=clips, out_audio=out, ducking_db=-12.0, loudnorm_i=target),
                cs.ProgressRecorder())
    x, rate = sf.read(str(out), dtype="float64", always_2d=True)
    assert abs(len(x) / rate - duration) <= 0.05
    mono = x.mean(axis=1)

    def level(t0: float, t1: float, f: float) -> float:
        return cs.band_level_db(mono, rate, t0, t1, f - 30, f + 30)

    assert level(3.3, 3.9, 520.0) > level(3.3, 3.9, 1500.0) + 20, "câu thứ hai không vang lên đúng mốc"
    assert level(3.3, 3.9, 300.0) > level(3.3, 3.9, 1500.0) + 20, "câu thứ nhất bị cắt khi câu hai bắt đầu"
    assert level(2.2, 2.8, 520.0) < level(2.2, 2.8, 300.0) - 20, "câu thứ hai vang trước mốc của nó"
    assert level(4.3, 4.9, 300.0) < level(4.3, 4.9, 520.0) - 20, "câu thứ nhất bị kéo dài quá khe"
    loud = cs.ebur128_measure(out)
    assert loud["i"] == pytest.approx(target, abs=1.0)
    assert loud["tp"] <= -1.0
