"""Adapter tts.f5tts_vi (F5-TTS tiếng Việt, checkpoint hynt).

Phần không cần model chạy ở venv core với f5_tts, torchaudio giả (tiến trình F5 giả sinh đúng số khung mel mà
fix_duration quy định, hoặc ước lượng theo byte như F5 khi không có fix_duration): capabilities theo kế hoạch,
mã lỗi, chuẩn hoá văn bản cho ref_text và câu sinh, cách đặt fix_duration (một đoạn, nhiều đoạn, câu ngắn),
khuếch đại mẫu quá nhỏ, cắt lặng đầu cuối, tất định theo seed. Phần model thật (@pytest.mark.model) chạy trong
venv f5tts: TOTAL_DURATION khớp đích, SPEED rút ngắn câu, "Ừ." ngắn hơn 1 giây, seed tất định.
"""

from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import sys
import types
from pathlib import Path
from typing import Any, Callable, Iterator

import numpy as np
import pytest
import soundfile as sf

from dubcore.adapters.tts.f5tts_vi import _fit_length
from dubcore.core import jobfile, progress, registry
from dubcore.core.audio_utils import speech_bounds, speech_span
from dubcore.core.config import default_paths, with_default_options, with_default_run
from dubcore.core.interfaces import AdapterError, TTSAdapter, TTSRequest, VoiceRef, stage_error
from dubcore.core.interfaces import DurationControl as DC
from dubcore.tts.duration import duration_factor_range, supported_duration_modes
from dubcore.tts.vi_normalize import normalize_vi

SR = 24_000
HOP = 256
FPS = SR / HOP
REF_TEXT = "The find also grants insight into the evolution of feathers in birds."


def make(**kw: Any) -> Any:
    params = {"ckpt_file": "/data/models/F5-TTS-Vietnamese-ViVoice/model_last.pt",
              "vocab_file": "/data/models/F5-TTS-Vietnamese-ViVoice/config.json",
              "vocoder_local_path": "/data/models/vocos-mel-24khz", **kw}
    return registry.create("tts", "f5tts_vi", params)


# ---- F5 giả ----

class FakeAudio(np.ndarray):
    """Tensor giả đủ cho adapter: shape, abs().max()."""

    def abs(self) -> np.ndarray:  # noqa: A003 - giống torch.Tensor.abs
        return np.abs(np.asarray(self))


class FakeF5:
    """utils_infer, model.utils và torchaudio giả. Ghi lại mọi lần gọi để kiểm."""

    def __init__(self, tmp: Path) -> None:
        self.tmp = tmp
        self.calls: list[dict[str, Any]] = []
        self.prep: list[tuple[str, str]] = []
        self.lead_s = 0.0
        self.tail_s = 0.0
        self.nan = False
        self.cache: dict[str, str] = {}

    # f5_tts.infer.utils_infer
    def preprocess_ref_audio_text(self, ref_audio: str, ref_text: str,
                                  show_info: Any = print) -> tuple[str, str]:
        assert ref_text.strip(), "adapter không được để F5 tự chạy Whisper"
        self.prep.append((ref_audio, ref_text))
        wav, sr = sf.read(ref_audio, dtype="float32")
        out = self.tmp / f"prep_{len(self.cache)}.wav"
        # giống F5: cắt lặng tuyệt đối dưới -42 dBFS, thêm 50 ms lặng
        loud = np.flatnonzero(np.abs(wav) > 10 ** (-42 / 20))
        wav = wav[loud[0]:loud[-1] + 1] if loud.size else wav[:0]
        sf.write(str(out), np.concatenate([wav, np.zeros(int(0.05 * sr), np.float32)]), sr)
        self.cache[ref_audio] = str(out)
        if not ref_text.endswith(". "):
            ref_text = ref_text + " " if ref_text.endswith(".") else ref_text + ". "
        return str(out), ref_text

    @staticmethod
    def chunk_text(text: str, max_chars: int = 135) -> list[str]:
        # như F5: tách sau dấu câu, gom tới khi vượt max_chars byte
        import re

        chunks, cur = [], ""
        for sent in re.split(r"(?<=[;:,.!?])\s+", text):
            if len(cur.encode("utf-8")) + len(sent.encode("utf-8")) <= max_chars:
                cur += sent + " " if sent and len(sent[-1].encode("utf-8")) == 1 else sent
            else:
                if cur:
                    chunks.append(cur.strip())
                cur = sent + " " if sent and len(sent[-1].encode("utf-8")) == 1 else sent
        if cur:
            chunks.append(cur.strip())
        return chunks

    def infer_batch_process(self, ref_audio: tuple[Any, int], ref_text: str, gen_text_batches: list[str],
                            model_obj: Any, vocoder: Any, **kw: Any) -> Iterator[tuple[Any, int, Any]]:
        audio, sr = ref_audio
        assert len(gen_text_batches) == 1, "adapter gọi từng đoạn một"
        gen = gen_text_batches[0]
        n24 = audio.shape[-1] if sr == SR else math.ceil(audio.shape[-1] * SR / sr)
        ref_frames = n24 // HOP
        fix = kw.get("fix_duration")
        speed = kw.get("speed", 1.0)
        if fix is not None:
            frames = int(fix * SR / HOP)
        else:
            if len(gen.encode("utf-8")) < 10:
                speed = 0.3
            per_byte = ref_frames / len(ref_text.encode("utf-8"))
            frames = ref_frames + int(per_byte * len(gen.encode("utf-8")) / speed)
        self.calls.append({"text": gen, "ref_text": ref_text, **kw})
        n = (frames - ref_frames) * HOP
        rng = np.random.default_rng(int(np.random.randint(0, 2**31 - 1)))  # theo seed_everything
        lead, tail = int(self.lead_s * SR), int(self.tail_s * SR)
        body = max(0, n - lead - tail)
        t = np.arange(body) / SR
        voiced = 0.3 * np.sin(2 * np.pi * 180 * t) * (0.8 + 0.2 * rng.random(body))
        wave = np.concatenate([np.zeros(lead), voiced, np.zeros(tail)])[:n].astype(np.float32)
        if self.nan:
            wave[:10] = np.nan
        yield wave, SR, None

    # f5_tts.model.utils
    @staticmethod
    def convert_char_to_pinyin(texts: list[str]) -> list[list[str]]:
        return [list(t) for t in texts]

    @staticmethod
    def seed_everything(seed: int = 0) -> None:
        np.random.seed(seed % (2**32))

    # torchaudio
    @staticmethod
    def load(path: str) -> tuple[FakeAudio, int]:
        wav, sr = sf.read(path, dtype="float32", always_2d=True)
        return wav.T.copy().view(FakeAudio), sr


@pytest.fixture
def fake_f5(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> FakeF5:
    fake = FakeF5(tmp_path)
    ui = types.ModuleType("f5_tts.infer.utils_infer")
    for name in ("preprocess_ref_audio_text", "chunk_text", "infer_batch_process"):
        setattr(ui, name, getattr(fake, name))
    ui._ref_audio_cache = fake.cache  # type: ignore[attr-defined]
    mu = types.ModuleType("f5_tts.model.utils")
    mu.convert_char_to_pinyin = fake.convert_char_to_pinyin  # type: ignore[attr-defined]
    mu.seed_everything = fake.seed_everything  # type: ignore[attr-defined]
    ta = types.ModuleType("torchaudio")
    ta.load = fake.load  # type: ignore[attr-defined]
    for name, mod in {"f5_tts": types.ModuleType("f5_tts"), "f5_tts.infer": types.ModuleType("f5_tts.infer"),
                      "f5_tts.model": types.ModuleType("f5_tts.model"), "f5_tts.infer.utils_infer": ui,
                      "f5_tts.model.utils": mu, "torchaudio": ta}.items():
        monkeypatch.setitem(sys.modules, name, mod)
    return fake


@pytest.fixture
def ref_wav(tmp_path: Path) -> Path:
    """Mẫu 4 s ở 16 kHz, tiếng to vừa (-10 dBFS đỉnh)."""
    t = np.arange(4 * 16_000) / 16_000
    path = tmp_path / "ref.wav"
    sf.write(str(path), (0.3 * np.sin(2 * np.pi * 150 * t)).astype(np.float32), 16_000, subtype="PCM_16")
    return path


@pytest.fixture
def tts(fake_f5: FakeF5, tmp_path: Path) -> Any:
    adapter = make()
    adapter._model = object()         # bỏ qua load(): phần nạp model kiểm riêng
    adapter._vocoder = object()
    adapter._vocab = set("abcdefghijklmnopqrstuvwxyz .,?!")
    return adapter


def _req(tmp: Path, ref: Path | None, text: str = "Sao giờ anh mới tới, tôi đợi anh lâu lắm rồi đấy?",
         name: str = "out.wav", ref_text: str = REF_TEXT, lang: str = "en", **kw: Any) -> TTSRequest:
    voice = None if ref is None else VoiceRef(wav_path=ref, text=ref_text, lang=lang)
    return TTSRequest(text=text, out_path=tmp / name, ref=voice, seed=kw.pop("seed", 1234), **kw)


# ---- capabilities, tham số ----

def test_capabilities_follow_plan() -> None:
    spec = registry.get_spec("tts", "f5tts_vi")
    assert spec.venv == "f5tts"
    tts = make()
    assert isinstance(tts, TTSAdapter)
    caps = tts.capabilities
    assert caps.clone and caps.clone_per_line and caps.needs_ref_text
    assert caps.languages == frozenset({"vi"}) and caps.sample_rate == SR and caps.needs_gpu
    assert set(caps.duration_controls) == {DC.NONE, DC.SPEED, DC.TOTAL_DURATION}
    assert caps.speed_range == (0.7, 1.5) and caps.max_ref_seconds == 12.0
    assert supported_duration_modes(caps)[:2] == [1, 2]
    lo, hi = duration_factor_range(caps)
    assert 0.5 <= lo <= hi <= 2.0
    assert "CC-BY-NC-SA-4.0" in caps.license


def test_import_and_create_stay_light() -> None:
    code = ("import sys; from dubcore.core import registry; "
            "registry.create('tts', 'f5tts_vi', {'ckpt_file': 'a.pt', 'vocab_file': 'v', "
            "'vocoder_local_path': 'd'}); "
            "print(sorted(m for m in ('torch', 'f5_tts', 'torchaudio', 'numpy.random') if m in sys.modules "
            "and m != 'numpy.random'))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "[]"


@pytest.mark.parametrize("bad", [{"vocoder_name": "bigvgan"}, {"duration_estimate": "bytes"}, {"nfe_step": 0},
                                 {"sec_per_syllable": 0}, {"device": "tpu"}, {"device": "cuda:x"},
                                 {"cpu_threads": 0}, {"nfe_step": "nhieu"}, {"cfg_strength": None},
                                 {"khong_co": 1}])
def test_bad_params_are_invalid_adapter_params(bad: dict[str, Any]) -> None:
    with pytest.raises(AdapterError) as ei:
        make(**bad)
    assert ei.value.code == "INVALID_ADAPTER_PARAMS"


def test_cpu_device_needs_no_gpu() -> None:
    """device cpu: capabilities không đòi GPU (vram 0); auto và cuda:N khai VRAM ước tính."""
    cpu = make(device="CPU", cpu_threads=4).capabilities
    assert cpu.needs_gpu is False and cpu.vram_gb == 0.0
    for dev in ("auto", "cuda", "cuda:1"):
        caps = make(device=dev).capabilities
        assert caps.needs_gpu is True and caps.vram_gb > 0


def test_resolve_device_and_cpu_threads(monkeypatch: pytest.MonkeyPatch) -> None:
    """auto chọn cpu khi không có CUDA và giới hạn số luồng theo cpu_threads (docs/adr/0724); cuda mà không
    có CUDA thì MODEL_LOAD_FAILED."""
    from dubcore.adapters.tts.f5tts_vi import _resolve_device

    threads: list[int] = []
    torch = types.ModuleType("torch")
    torch.cuda = types.SimpleNamespace(is_available=lambda: False)  # type: ignore[attr-defined]
    torch.set_num_threads = threads.append  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "torch", torch)
    assert _resolve_device("auto", 3) == "cpu" and threads == [3]
    assert _resolve_device("cpu", None) == "cpu" and threads == [3]
    with pytest.raises(AdapterError) as ei:
        _resolve_device("cuda", 3)
    assert ei.value.code == "MODEL_LOAD_FAILED"
    torch.cuda = types.SimpleNamespace(is_available=lambda: True)  # type: ignore[attr-defined]
    assert _resolve_device("auto", 3) == "cuda" and threads == [3]   # GPU: không đổi số luồng


def test_yaml_preset_creates_adapter(pipeline_cfg: dict[str, Any]) -> None:
    for oom in (0, 1):
        st = registry.resolve_stage(pipeline_cfg, "tts", "gpu12", oom, preset="f5tts_vi")
        tts = registry.create_from_config("tts", st)
        assert tts.nfe_step == (16 if oom else 32)
        assert tts.lowercase and tts.sec_per_syllable == st["duration"]["sec_per_syllable"]


def test_missing_checkpoint_is_model_load_failed(tmp_path: Path) -> None:
    tts = make(ckpt_file=str(tmp_path / "khong_co.pt"), vocab_file=str(tmp_path / "v.json"),
               vocoder_local_path=str(tmp_path))
    with pytest.raises(AdapterError) as ei:
        tts.load()
    assert ei.value.code == "MODEL_LOAD_FAILED" and "ckpt_file" in str(ei.value)
    assert tts._model is None


# ---- mã lỗi ----

def test_synthesize_before_load(tmp_path: Path, ref_wav: Path) -> None:
    with pytest.raises(AdapterError) as ei:
        make().synthesize(_req(tmp_path, ref_wav))
    assert ei.value.code == "MODEL_NOT_LOADED"


@pytest.mark.parametrize("ref_text", ["", "   "])
def test_ref_text_required(tts: Any, fake_f5: FakeF5, tmp_path: Path, ref_wav: Path, ref_text: str) -> None:
    with pytest.raises(AdapterError) as ei:
        tts.synthesize(_req(tmp_path, ref_wav, ref_text=ref_text))
    assert ei.value.code == "REF_TEXT_REQUIRED"
    error, code = stage_error("tts", ei.value)
    assert (error["code"], code, error["details"]["adapter_code"]) == ("TTS_FAILED", 15, "REF_TEXT_REQUIRED")
    with pytest.raises(AdapterError) as ei:
        tts.synthesize(_req(tmp_path, None))
    assert ei.value.code == "REF_TEXT_REQUIRED"
    assert fake_f5.prep == [] and fake_f5.calls == []


def test_unsupported_language_control_and_target(tts: Any, tmp_path: Path, ref_wav: Path) -> None:
    cases = [({"lang": "fr"}, "LANGUAGE_NOT_SUPPORTED"),
             ({"control": DC.TOKENS, "target_duration": 2.0}, "DURATION_CONTROL_UNSUPPORTED"),
             ({"control": DC.TOTAL_DURATION}, "INVALID_TARGET_DURATION"),
             ({"control": DC.TOTAL_DURATION, "target_duration": 0.0}, "INVALID_TARGET_DURATION"),
             ({"control": DC.SPEED, "speed": 2.0}, "TTS_FAILED")]
    for kw, code in cases:
        lang = kw.pop("lang", "vi")
        req = _req(tmp_path, ref_wav, **kw)
        req.lang = lang
        with pytest.raises(AdapterError) as ei:
            tts.synthesize(req)
        assert ei.value.code == code, kw


def test_missing_ref_file_and_silent_ref(tts: Any, tmp_path: Path) -> None:
    with pytest.raises(AdapterError) as ei:
        tts.synthesize(_req(tmp_path, tmp_path / "khong_co.wav"))
    assert ei.value.code == "TTS_FAILED"
    silent = tmp_path / "silent.wav"
    sf.write(str(silent), np.zeros(16_000 * 3, np.float32), 16_000)
    with pytest.raises(AdapterError) as ei:
        tts.synthesize(_req(tmp_path, silent))
    assert ei.value.code == "TTS_FAILED" and "không có tiếng" in str(ei.value)


def test_nan_output_is_tts_failed(tts: Any, fake_f5: FakeF5, tmp_path: Path, ref_wav: Path) -> None:
    fake_f5.nan = True
    with pytest.raises(AdapterError) as ei:
        tts.synthesize(_req(tmp_path, ref_wav))
    assert ei.value.code == "TTS_FAILED"
    assert not (tmp_path / "out.wav").exists()


# ---- văn bản ----

def test_text_normalization_matches_plan(tts: Any, fake_f5: FakeF5, tmp_path: Path, ref_wav: Path) -> None:
    """ref_text và câu sinh đều NFC chữ thường; normalize_vi chỉ cho tiếng Việt; F5 không tự chạy ASR."""
    tts.synthesize(_req(tmp_path, ref_wav, text="Năm 2024 có 365 ngày.",
                        ref_text="I paid 20 dollars in 2024"))
    ref_audio, ref_text = fake_f5.prep[0]
    assert ref_text == "i paid 20 dollars in 2024"        # tiếng Anh: không đọc số theo tiếng Việt
    call = fake_f5.calls[0]
    assert call["text"] == normalize_vi("Năm 2024 có 365 ngày.").lower()
    assert "hai nghìn không trăm hai mươi tư" in call["text"]
    assert call["ref_text"] == "i paid 20 dollars in 2024. "
    tts.synthesize(_req(tmp_path, ref_wav, ref_text="Có 2 người.", lang="vi"))
    assert fake_f5.prep[-1][1] == "có hai người."


def test_lowercase_can_be_disabled(fake_f5: FakeF5, tmp_path: Path, ref_wav: Path) -> None:
    tts = make(lowercase=False, normalize_text=False)
    tts._model, tts._vocoder = object(), object()
    tts.synthesize(_req(tmp_path, ref_wav, text="Có 2 Người."))
    assert fake_f5.calls[0]["text"] == "Có 2 Người."


def test_ref_oov_ratio(tts: Any, tmp_path: Path, ref_wav: Path) -> None:
    res = tts.synthesize(_req(tmp_path, ref_wav, ref_text="但鸟类还是", lang="zh"))
    # 5 chữ Hán + ". " (dấu chấm và cách có trong vocab giả): 5/7 ngoài vocab
    assert res.meta["ref_oov_ratio"] == pytest.approx(5 / 7, abs=1e-3)
    assert res.meta["cross_lingual"] is True and res.meta["ref_lang"] == "zh"


# ---- thời lượng ----

def _frames(path: Path) -> int:
    return sf.info(str(path)).frames


def test_total_duration_single_chunk_hits_target(tts: Any, fake_f5: FakeF5, tmp_path: Path,
                                                  ref_wav: Path) -> None:
    """Đích dưới 1 s: khung nới thêm 0,6 s (F5 thật để lặng nửa đầu khung ngắn), cắt lặng đầu, vẫn đúng
    đích."""
    fake_f5.lead_s = 0.6
    for target in (0.4, 0.75, 1.37, 2.68, 3.0):
        res = tts.synthesize(_req(tmp_path, ref_wav, control=DC.TOTAL_DURATION, target_duration=target))
        assert res.meta["n_chunks"] == 1
        assert abs(_frames(res.wav_path) - round(target * SR)) <= HOP, target
        assert abs(res.duration - target) <= 1 / FPS
        fix = fake_f5.calls[-1]["fix_duration"]
        lead = 0.6 if target < 1.0 else 0.0
        assert fix == pytest.approx(res.meta["ref_seconds"] + target + lead, abs=2 / FPS)
        assert res.meta["short_lead_chunks"] == (1 if lead else 0)
        assert fake_f5.calls[-1]["speed"] == 1.0


def test_total_duration_multi_chunk_compensates_cross_fade(tts: Any, fake_f5: FakeF5, tmp_path: Path,
                                                           ref_wav: Path) -> None:
    long = ("Hôm qua tôi đi bộ từ nhà ra chợ để mua rau và thịt, rồi ghé qua tiệm sách cũ ở đầu phố. "
            "Ông chủ tiệm kể cho tôi nghe về những cuốn sách quý hiếm mà ông đã sưu tầm suốt ba mươi "
            "năm qua. ") * 3
    res = tts.synthesize(_req(tmp_path, ref_wav, text=long, control=DC.TOTAL_DURATION, target_duration=24.0))
    n = res.meta["n_chunks"]
    assert n > 1 and len(fake_f5.calls) == n
    assert abs(res.duration - 24.0) <= 1 / FPS        # tốt hơn dung sai 0,05 + 0,011 × n của bộ kiểm chung
    assert isinstance(res.meta["fix_duration"], list) and len(res.meta["fix_duration"]) == n


def test_short_text_never_hits_speed_03(tts: Any, fake_f5: FakeF5, tmp_path: Path, ref_wav: Path) -> None:
    """"Ừ." (dưới 10 byte): fix_duration = mẫu + ước lượng âm tiết / speed ở mọi chế độ không đặt độ dài."""
    for kw in ({}, {"control": DC.SPEED, "speed": 1.25}):
        res = tts.synthesize(_req(tmp_path, ref_wav, text="Ừ.", **kw))
        call = fake_f5.calls[-1]
        assert call["fix_duration"] is not None and res.meta["short_text_fix"] is True
        speed = kw.get("speed", 1.0)
        assert call["fix_duration"] - res.meta["ref_seconds"] == pytest.approx(0.3 / speed + 0.6, abs=2 / FPS)
        assert speech_span(res.wav_path) < 1.0


def test_short_chunk_lead_silence_is_cut(tts: Any, fake_f5: FakeF5, tmp_path: Path, ref_wav: Path) -> None:
    """F5 thật dồn tiếng của đoạn ngắn về cuối khung: adapter cắt phần lặng đầu, giữ 40 ms trước tiếng."""
    fake_f5.lead_s = 0.5
    res = tts.synthesize(_req(tmp_path, ref_wav, text="Vâng.", name="v.wav"))
    wav, sr = sf.read(str(res.wav_path))
    start, end = speech_bounds(wav, sr)
    assert start / sr <= 0.06 and res.meta["lead_cut_s"] == pytest.approx(0.46, abs=0.04)
    assert res.duration == pytest.approx(0.3 + 0.6 - 0.46, abs=0.03)
    long = tts.synthesize(_req(tmp_path, ref_wav, name="l.wav"))   # câu đủ dài: không nới, không cắt
    assert long.meta["short_lead_chunks"] == 0 and long.meta["lead_cut_s"] == 0.0


def test_fit_length_keeps_speech() -> None:
    sr = SR
    t = np.arange(int(0.3 * sr)) / sr
    voiced = (0.3 * np.sin(2 * np.pi * 200 * t)).astype(np.float32)
    wav = np.concatenate([np.zeros(int(0.04 * sr), np.float32), voiced, np.zeros(int(0.5 * sr), np.float32)])
    out = _fit_length(wav, sr, int(0.5 * sr))
    assert len(out) == int(0.5 * sr) and speech_bounds(out, sr)[0] <= int(0.05 * sr)
    out = _fit_length(wav[:int(0.36 * sr)], sr, int(0.6 * sr))       # thiếu: đệm lặng cuối
    assert len(out) == int(0.6 * sr) and not np.any(out[int(0.36 * sr):])
    out = _fit_length(wav, sr, int(0.2 * sr))                        # tiếng dài hơn đích: giữ phần có tiếng
    assert int(0.3 * sr) <= len(out) <= int(0.36 * sr)


def test_duration_estimate_modes(fake_f5: FakeF5, tmp_path: Path, ref_wav: Path) -> None:
    text = "Sao giờ anh mới tới, tôi đợi anh lâu lắm rồi đấy?"
    syl = make()
    syl._model, syl._vocoder = object(), object()
    a = syl.synthesize(_req(tmp_path, ref_wav, text=text, name="a.wav"))
    assert fake_f5.calls[-1]["fix_duration"] is not None
    # 12 âm tiết × 0,22 + 1 nghỉ × 0,15
    assert a.duration == pytest.approx(12 * 0.22 + 0.15, abs=0.02)
    fast = syl.synthesize(_req(tmp_path, ref_wav, text=text, name="f.wav", control=DC.SPEED, speed=1.25))
    assert fast.duration == pytest.approx(a.duration / 1.25, abs=0.02)
    f5 = make(duration_estimate="f5")
    f5._model, f5._vocoder = object(), object()
    b = f5.synthesize(_req(tmp_path, ref_wav, text=text, name="b.wav"))
    assert fake_f5.calls[-1]["fix_duration"] is None and b.meta["fix_duration"] is None
    c = f5.synthesize(_req(tmp_path, ref_wav, text="Ừ.", name="c.wav"))
    assert fake_f5.calls[-1]["fix_duration"] is not None and c.meta["short_text_fix"] is True


def test_edges_trimmed_except_total_duration(tts: Any, fake_f5: FakeF5, tmp_path: Path,
                                             ref_wav: Path) -> None:
    fake_f5.lead_s, fake_f5.tail_s = 0.6, 0.5
    res = tts.synthesize(_req(tmp_path, ref_wav))
    wav, _ = sf.read(str(res.wav_path))
    lead = np.flatnonzero(np.abs(wav) > 1e-3)[0] / SR
    tail = (len(wav) - np.flatnonzero(np.abs(wav) > 1e-3)[-1]) / SR
    assert lead <= 0.25 and tail <= 0.25
    total = tts.synthesize(_req(tmp_path, ref_wav, name="t.wav", control=DC.TOTAL_DURATION,
                                target_duration=3.0))
    assert total.duration == pytest.approx(3.0, abs=1 / FPS)   # TOTAL_DURATION giữ nguyên độ dài đặt


def test_wav_format_and_seed(tts: Any, tmp_path: Path, ref_wav: Path) -> None:
    a = tts.synthesize(_req(tmp_path, ref_wav, name="a.wav", seed=42))
    b = tts.synthesize(_req(tmp_path, ref_wav, name="b.wav", seed=42))
    c = tts.synthesize(_req(tmp_path, ref_wav, name="c.wav", seed=43))
    info = sf.info(str(a.wav_path))
    assert (info.samplerate, info.channels, info.subtype) == (SR, 1, "PCM_16")
    wa, wb, wc = (sf.read(str(r.wav_path))[0] for r in (a, b, c))
    assert np.array_equal(wa, wb) and not np.array_equal(wa, wc)
    assert a.sample_rate == SR and a.seed == 42 and a.meta["adapter"] == "f5tts_vi"


def test_quiet_ref_is_amplified_and_cleaned(tts: Any, fake_f5: FakeF5, tmp_path: Path) -> None:
    """Mẫu đỉnh -48 dBFS (như en_5s.wav gốc): F5 coi là lặng hết; adapter khuếch đại vào file tạm."""
    t = np.arange(4 * 16_000) / 16_000
    quiet = tmp_path / "quiet.wav"
    sf.write(str(quiet), (0.004 * np.sin(2 * np.pi * 150 * t)).astype(np.float32), 16_000, subtype="PCM_16")
    res = tts.synthesize(_req(tmp_path, quiet))
    used = Path(fake_f5.prep[0][0])
    assert used != quiet and used.is_file() and res.meta["ref_gain_db"] > 40
    assert float(np.abs(sf.read(str(used))[0]).max()) == pytest.approx(0.7, abs=0.01)
    tts.synthesize(_req(tmp_path, quiet, name="again.wav"))
    assert Path(fake_f5.prep[1][0]) == used            # nhớ theo (đường dẫn, cỡ, mtime)
    prepped = list(fake_f5.cache.values())
    tts.unload()
    assert not used.exists() and not any(Path(p).exists() for p in prepped)
    assert fake_f5.cache == {}


def test_split_frames_and_cross_fade_join() -> None:
    from dubcore.adapters.tts.f5tts_vi import _cross_fade_join, _split_frames

    for total, weights in ((300, [10, 20, 30]), (7, [1, 1, 1]), (1000, [3, 97])):
        parts = _split_frames(total, weights)
        assert sum(parts) == total and all(p >= 1 for p in parts)
    a, b = np.ones(1000, np.float32), np.ones(800, np.float32)
    joined = _cross_fade_join([a, b], 200)
    assert len(joined) == 1000 + 800 - 200 and np.allclose(joined, 1.0)


# ---- khâu tts thật với F5 giả ----

STAGE_LINES = [   # (giây, lời Việt): câu vừa khe, câu ngắn "Ừ.", câu dài hơn khe (nén trong ngân sách 1,3)
    (2.9, "Sao giờ anh mới tới, tôi đợi anh lâu lắm rồi đấy?"),
    (1.2, "Ừ."),
    (2.2, "Hôm qua tôi đi bộ từ nhà ra chợ để mua rau và thịt."),
]


def _stage_job(data_dir: Path, ref: Path) -> Path:
    """Job đã duyệt: SPK_0 clone với refs/SPK_0.wav và ref_text tiếng Anh như khâu diarize ghi."""
    jd = data_dir / "jobs" / "job_7k2m9qxa"
    (jd / "refs").mkdir(parents=True, exist_ok=True)
    (jd / "refs" / "SPK_0.wav").write_bytes(ref.read_bytes())
    segments, t = [], 1.0
    for i, (slot, vi) in enumerate(STAGE_LINES, start=1):
        segments.append({"id": i, "start": t, "end": round(t + slot, 2), "speaker": "SPK_0",
                         "addressee": None, "text": "source line", "words": [], "vi": vi, "vi_edited": False,
                         "vi_max_chars": 60, "tts_stale": False, "tts": None})
        t = round(t + slot + 1.0, 2)
    job = {"job_id": "job_7k2m9qxa", "video": "input/source.mp4", "status": "running", "source_lang": "en",
           "duration": t + 1.0, "options": {"tts": {"adapter": "f5tts_vi", "duration_mode": 2}}, "run_no": 1,
           "run": {"run_no": 1, "from_stage": None, "only_stale": False, "keep_manual_edits": True},
           "speakers": {"SPK_0": {"name": "Nhân vật 1", "voice_mode": "clone", "voice_id": None,
                                  "ref_audio": "refs/SPK_0.wav", "ref_text": REF_TEXT, "ref_lang": "en"}},
           "segments": segments}
    jobfile.save(jd, job)
    return jd


def _stage_cfg(cfg: dict[str, Any], jd: Path, preset: str) -> dict[str, Any]:
    """cfg như dubcore.run dựng cho khâu tts với --preset (paths trỏ vào thư mục dữ liệu của test)."""
    job = jobfile.load(jd)
    st = registry.resolve_stage(cfg, "tts", "gpu12", 0, preset, job.get("options"))
    st["borrow_max_s"] = 0.0   # kiểm luật nén, too_long trên đúng khe; lấn khoảng trống (ADR 1025) test riêng
    data = jd.parents[1]
    return {"interface_version": "1.0", "command": "tts", "stage": "tts", "profile": "gpu12",
            "device": "cuda", "degrade": 0, "oom_level": 0, "adapter": st["adapter"], "preset": preset,
            "job_dir": str(jd),
            "run": with_default_run(job.get("run"), job.get("run_no")),
            "options": with_default_options(cfg, job.get("options")), "stages": {"tts": st},
            "stages_default": {"tts": st},
            "paths": {**default_paths(cfg), "data_dir": str(data), "jobs_dir": str(data / "jobs"),
                      "voices_dir": str(data / "voices")}}


def test_tts_stage_with_f5_preset(fake_f5: FakeF5, ref_wav: Path, tmp_path: Path,
                                  pipeline_cfg: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
                                  require_ffmpeg: str) -> None:
    """dubcore.tts.stage.run với preset f5tts_vi (F5 giả, bỏ qua nạp checkpoint): mức 2 chạy native bằng
    TOTAL_DURATION, câu dài hơn khe được nén trong ngân sách 1,3 và gắn too_long khi vẫn tràn, "Ừ." không bị
    kéo dài, job.json hợp lệ theo schema và giữ meta của adapter (ref_seconds, n_chunks, ref_oov_ratio...)."""
    from dubcore.adapters.tts.f5tts_vi import F5TTSVi
    from dubcore.tts import stage as tts_stage

    def fake_load(self: Any) -> None:
        self._model, self._vocoder = object(), object()
        self._vocab = set("abcdefghijklmnopqrstuvwxyz .,?!")

    monkeypatch.setattr(F5TTSVi, "_load", fake_load)
    jd = _stage_job(tmp_path / "data", ref_wav)
    ch = progress.MemoryChannel("tts")
    progress.set_current(ch)
    try:
        tts_stage.run(jd, _stage_cfg(pipeline_cfg, jd, "f5tts_vi"), ch)
    finally:
        progress.set_current(None)
    job = jobfile.load(jd, validate=True)
    assert ch.of("metrics") and ch.of("metrics")[0]["adapter"] == "f5tts_vi"
    for seg, (slot, _vi) in zip(job["segments"], STAGE_LINES):
        t = seg["tts"]
        assert t["adapter"] == "f5tts_vi" and t["strategy"] == "native" and t["control"] == "total_duration"
        assert t["total_speedup"] <= 1.3 + 1e-9 and t["target_duration"] == slot
        assert t["meta"]["ref_lang"] == "en" and t["meta"]["cross_lingual"] is True
        assert t["meta"]["n_chunks"] == 1 and 0.0 <= t["meta"]["ref_oov_ratio"] <= 1.0
        info = sf.info(str(jd / t["audio"]))
        assert (info.samplerate, info.channels, info.subtype) == (SR, 1, "PCM_16")
    fit, short, long = (s["tts"] for s in job["segments"])
    assert fit["duration"] <= 2.9 * 1.05 and fit["too_long"] is False
    assert short["duration"] < 1.0 and short["total_speedup"] == pytest.approx(1.0)   # không làm chậm
    assert long["meta"]["native_target"] >= 2.2 and long["total_speedup"] > 1.0      # nén trong ngân sách
    # 14 âm tiết × 0,22 s = 3,23 s: nén tối đa 1,3 lần vẫn dài hơn khe 2,2 s -> too_long
    assert long["too_long"] is True and job["segments"][2]["flags"]["too_long"] is True


# ---- model thật (venv f5tts) ----

_REAL = r"""
import json, sys
from pathlib import Path
from dubcore.core import registry
from dubcore.core.audio_utils import speech_span
from dubcore.core.interfaces import TTSRequest, VoiceRef, DurationControl as DC
import soundfile as sf
p, out, ref = json.loads(sys.argv[1]), Path(sys.argv[2]), json.loads(sys.argv[3])
if p["device"] == "cuda":   # đã giữ khoá gpu.lock: kiểm lại VRAM trống, thiếu thì chạy CPU
    import subprocess
    try:
        free = int(subprocess.run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                                  capture_output=True, text=True, timeout=20).stdout.split()[0])
    except Exception:
        free = 0
    if free < 9000:
        p.update(device="cpu", nfe_step=8, cpu_threads=4)
tts = registry.create("tts", "f5tts_vi", p)
tts.load()
voice = VoiceRef(wav_path=Path(ref["wav"]), text=ref["text"], lang=ref["lang"])
text = "sao giờ anh mới tới, tôi đợi anh lâu lắm rồi đấy?"
res = {}
for name, txt, kw in [("a", text, {}), ("b", text, {}), ("fast", text, {"control": DC.SPEED, "speed": 1.25}),
                      ("total", "chúng ta đi thôi nào.",
                       {"control": DC.TOTAL_DURATION, "target_duration": 3.0}),
                      ("u", "ừ.", {})]:
    r = tts.synthesize(TTSRequest(text=txt, out_path=out / f"{name}.wav", ref=voice, seed=1234, **kw))
    res[name] = {"span": speech_span(r.wav_path), "dur": r.duration, "sr": r.sample_rate,
                 "frames": sf.info(str(r.wav_path)).frames}
tts.unload()
res["device"] = p["device"]
print(json.dumps(res))
"""


def _gpu_free_mb() -> int:
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=20, check=True)
        return int(out.stdout.split()[0])
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return 0


def _child(python: Path, args: list[str], repo_root: Path, gpu: bool) -> tuple[list[str], dict[str, str]]:
    """Lệnh và môi trường của tiến trình con chạy model thật. Luôn chạy dưới flock .cache/heavy.lock (mỗi
    lúc chỉ một tiến trình nạp model trên cả máy, RAM dùng chung); GPU thêm flock .cache/gpu.lock (GPU dùng
    chung); CPU thì ẩn CUDA và giới hạn luồng (máy bận: torch dùng mọi lõi thì tranh nhau)."""
    env = {**os.environ, "HF_HUB_OFFLINE": "1"}
    cmd = [str(python), "-c", *args]
    lock_dir = repo_root / ".cache"
    lock_dir.mkdir(parents=True, exist_ok=True)
    if gpu and shutil.which("flock"):
        cmd = ["flock", "-w", "3600", str(lock_dir / "gpu.lock"), *cmd]
    elif not gpu:
        env.update(CUDA_VISIBLE_DEVICES="", OMP_NUM_THREADS="4")
    if shutil.which("flock"):
        cmd = ["flock", "-w", "7200", str(lock_dir / "heavy.lock"), *cmd]
    return cmd, env


@pytest.mark.model
@pytest.mark.timeout(7200)   # CPU khi GPU bận: nạp checkpoint và sinh vài câu mất nhiều phút
def test_real_f5_controls(require_venv: Callable[[str], Path], require_model: Callable[[str], Path],
                          repo_root: Path, tmp_path: Path) -> None:
    """Chạy GPU (dưới flock .cache/gpu.lock) khi còn >= 9 GB trống, không thì CPU với nfe_step 8 cho nhanh
    (DUB_TEST_DEVICE=cpu ép CPU): TOTAL_DURATION 3,0 ± 0,05 s, SPEED 1,25 ngắn hơn ít nhất 12 %, "ừ." dưới
    1 s, cùng seed cùng kết quả."""
    python = require_venv("f5tts")
    ckpt = require_model("F5-TTS-Vietnamese-ViVoice/model_last.pt")
    vocos = require_model("vocos-mel-24khz")
    media = repo_root / "dubcore" / "tests" / "fixtures" / "media"
    gpu = os.environ.get("DUB_TEST_DEVICE", "auto") != "cpu" and _gpu_free_mb() >= 9000
    params: dict[str, Any] = {"ckpt_file": str(ckpt), "vocab_file": str(ckpt.parent / "config.json"),
                              "vocoder_local_path": str(vocos), "device": "cuda", "nfe_step": 32}
    if not gpu:
        params.update(device="cpu", nfe_step=8, cpu_threads=4)
    ref = {"wav": str(media / "vi_ref_6s.wav"),
           "text": "Những cặp đôi này đã quyết định lên kế hoạch nhận con nuôi.",
           "lang": "vi"}
    cmd, env = _child(python, [_REAL, json.dumps(params), str(tmp_path), json.dumps(ref)], repo_root, gpu)
    proc = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=7200, check=False)
    assert proc.returncode == 0, proc.stderr[-3000:]
    res = json.loads(proc.stdout.strip().splitlines()[-1])
    assert res["a"]["sr"] == SR and res["a"]["frames"] == res["b"]["frames"]
    assert res["total"]["dur"] == pytest.approx(3.0, abs=0.05)
    assert res["fast"]["span"] <= 0.88 * res["a"]["span"]
    assert 0.1 <= res["u"]["span"] < 1.0
