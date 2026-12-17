"""Adapter tts.f5tts_vi: F5-TTS tiếng Việt (checkpoint hynt/F5-TTS-Vietnamese-ViVoice, kiến trúc F5TTS_Base).

Chạy trong venv "f5tts" (envs/f5tts ghim f5-tts==1.1.22). Theo adapter mẫu của code khung
(docs/spec/03-kiến-trúc-adapter--05-code-khung.md) và mục F5-TTS của "Adapter dự kiến". API đã đọc trong
f5_tts-1.1.22 (f5_tts/infer/utils_infer.py, f5_tts/model/utils.py):
  load_vocoder(vocoder_name="vocos", is_local=True, local_path=...): đọc {local_path}/config.yaml và
      {local_path}/pytorch_model.bin, không tải từ HF;
  preprocess_ref_audio_text(ref_audio, ref_text, show_info): cắt mẫu về tối đa khoảng 12 s, thêm 50 ms lặng,
      thêm ". " cuối ref_text; ref_text rỗng thì TỰ chạy Whisper (adapter cấm: REF_TEXT_REQUIRED);
  infer_process: max_chars = byte(ref_text) / ref_sec × (22 - ref_sec) × speed rồi chunk_text; các đoạn sinh
      SONG SONG trong ThreadPoolExecutor rồi nối bằng cross-fade;
  infer_batch_process: fix_duration là TỔNG mẫu + câu sinh (giây), đổi ra khung 256 mẫu bằng int(); đoạn dưới
      10 byte mà fix_duration=None thì speed bị ép 0.3.

Khác adapter mẫu (docs/adr/0750):
- Checkpoint hynt (5,4 GB) chứa cả optimizer: adapter tự dựng CFM như load_model rồi đọc riêng
  ema_model_state_dict bằng torch.load(mmap=True) trên CPU, thay vì load_model đọc cả file thẳng vào GPU.
- Adapter tự chia đoạn đúng công thức của infer_process rồi gọi infer_batch_process TUẦN TỰ từng đoạn (cùng
  seed cho cùng kết quả cả với câu nhiều đoạn), tự nối cross-fade như F5; với TOTAL_DURATION adapter chia số
  khung đích cho các đoạn (đã cộng bù cross-fade) nên tổng khớp đích tới một khung.
- device "auto" (mặc định): cuda nếu có, không thì cpu (máy không GPU); "cpu" thì capabilities không đòi GPU,
  cpu_threads (tuỳ chọn) giới hạn số luồng torch như docs/adr/0724.
- duration_estimate "syllables" (mặc định): khi không đặt thời lượng, adapter tự đặt fix_duration theo ước
  lượng âm tiết / speed thay cho ước lượng theo byte của F5 (sai khi mẫu là tiếng Anh/Trung còn câu sinh là
  tiếng Việt có dấu); "f5" giữ đúng cách của F5 (chỉ câu dưới 10 byte mới tự đặt, như code khung).
"""

from __future__ import annotations

import logging
import math
import os
import unicodedata
from pathlib import Path
from typing import Any

from dubcore.core.audio_utils import estimate_speech_seconds, speech_bounds, write_wav
from dubcore.core.interfaces import (
    AdapterBase,
    AdapterError,
    Stage,
    TTSCapabilities,
    TTSRequest,
    TTSResult,
    free_cuda,
)
from dubcore.core.interfaces import DurationControl as DC
from dubcore.core.registry import register
from dubcore.tts.vi_normalize import normalize_vi

log = logging.getLogger(__name__)

SAMPLE_RATE = 24_000           # target_sample_rate của F5 (utils_infer.py)
HOP_LENGTH = 256               # một khung mel = 256 mẫu ≈ 10,7 ms
SHORT_TEXT_BYTES = 10          # đoạn dưới 10 byte mà không có fix_duration thì F5 ép speed 0.3
MAX_REF_SECONDS = 12.0         # preprocess_ref_audio_text cắt mẫu về khoảng 12 s
CHUNK_SECONDS = 22.0           # hằng số trong công thức max_chars của infer_process
MAX_EDGE_SILENCE_S = 0.2       # lặng đầu, cuối tối đa giữ lại khi sinh tự do (control none, speed)
OOV_WARN_RATIO = 0.05          # ref_oov_ratio trên 5 % thì cảnh báo (mục Kiểm thử chung)
SPEED_RANGE = (0.7, 1.5)       # giới hạn tự đặt, F5 không chặn
DURATION_ESTIMATES = ("syllables", "f5")
VOCODERS = ("vocos",)          # bigvgan cần mã third_party của F5, không có trong wheel
DEVICES = ("auto", "cuda", "cpu")   # và cuda:N
VRAM_GB = 4.0                  # ước tính của kế hoạch (DiT Base fp16 + Vocos); số đo ở docs/adr/0750
QUIET_REF_PEAK = 0.1           # mẫu có đỉnh dưới -20 dBFS: F5 coi cả mẫu là lặng (ngưỡng -50/-42 dBFS cứng)
REF_PEAK = 0.7                 # đỉnh sau khi khuếch đại mẫu quá nhỏ (khoảng -3 dBFS)
MIN_REF_SECONDS = 1.0          # mẫu sau khi F5 cắt lặng ngắn hơn thì không clone được
# Đoạn sinh ngắn (dưới 1 s): F5 dồn tiếng về cuối khung, khoảng nửa đầu là lặng (đo: "ừ." khung 1,0 s có
# tiếng ở 0,5-0,94 s; khung 0,3-0,5 s ra file lặng). Adapter nới khung thêm SHORT_LEAD_S rồi cắt lặng đầu.
SHORT_GEN_S = 1.0
SHORT_LEAD_S = 0.6
LEAD_KEEP_S = 0.04             # lặng giữ lại trước tiếng khi cắt phần lặng đầu của đoạn ngắn
BOUNDS_SLOP_S = 0.03           # speech_bounds làm tròn theo khung 25 ms: vượt đích ít hơn thế coi là vừa


def _quiet(*_args: Any, **_kwargs: Any) -> None:
    """Thay cho show_info=print của F5-TTS."""


def _resolve_device(device: str, cpu_threads: int | None) -> str:
    """"auto": cuda nếu torch thấy GPU, không thì cpu. Chạy CPU mà có cpu_threads thì giới hạn số luồng torch
    (docs/adr/0724). Chỉ gọi trong load()."""
    import torch

    if device == "auto":
        device = "cuda" if torch.cuda.is_available() else "cpu"
    elif device.startswith("cuda") and not torch.cuda.is_available():
        raise AdapterError("MODEL_LOAD_FAILED", f"f5tts_vi: device {device} nhưng không có CUDA")
    if device == "cpu" and cpu_threads:
        torch.set_num_threads(cpu_threads)
    return device


def _frames_24k(n_samples: int, sr: int) -> int:
    """Số khung mel của mẫu sau khi F5 đổi sang 24 kHz (torchaudio Resample ra ceil(n × 24000 / sr) mẫu)."""
    n24 = n_samples if sr == SAMPLE_RATE else math.ceil(n_samples * SAMPLE_RATE / sr)
    return n24 // HOP_LENGTH


def _split_frames(total: int, weights: list[int]) -> list[int]:
    """Chia total khung theo trọng số (số byte từng đoạn), làm tròn kiểu phần dư lớn nhất; mỗi đoạn >= 1."""
    wsum = float(sum(weights)) or 1.0
    raw = [total * w / wsum for w in weights]
    out = [max(1, int(math.floor(x))) for x in raw]
    rest = total - sum(out)
    order = sorted(range(len(raw)), key=lambda i: raw[i] - math.floor(raw[i]), reverse=True)
    for i in order[:max(0, rest)]:
        out[i] += 1
    return out


def _cross_fade_join(waves: list[Any], cross_fade_samples: int) -> Any:
    """Nối các đoạn giống hệt infer_batch_process của F5 (fade tuyến tính trên phần chồng)."""
    import numpy as np

    final = waves[0]
    for nxt in waves[1:]:
        n = min(cross_fade_samples, len(final), len(nxt))
        if n <= 0:
            final = np.concatenate([final, nxt])
            continue
        mixed = final[-n:] * np.linspace(1, 0, n) + nxt[:n] * np.linspace(0, 1, n)
        final = np.concatenate([final[:-n], mixed, nxt[n:]])
    return final


def _fit_length(wav: Any, sr: int, n: int) -> Any:
    """Đưa về đúng n mẫu sau khi đã cắt lặng đầu của đoạn ngắn: giữ phần có tiếng, lấy thêm tối đa
    LEAD_KEEP_S lặng trước tiếng và phần sau tiếng cho đủ n, thiếu thì đệm lặng ở cuối. Riêng phần có tiếng
    dài hơn n (quá BOUNDS_SLOP_S) thì trả đúng phần có tiếng (khâu tts đo lại và xử lý phần tràn)."""
    import numpy as np

    start, end = speech_bounds(wav, sr, 40.0)
    if end <= start:
        start = end = 0
    if end - start > n + int(BOUNDS_SLOP_S * sr):
        return wav[start:end]
    pre = min(start, int(LEAD_KEEP_S * sr), max(0, n - (end - start)))
    out = wav[start - pre:start - pre + n]
    return np.concatenate([out, np.zeros(n - len(out), dtype=wav.dtype)])


def _limit_edges(wav: Any, sr: int, keep_s: float) -> Any:
    """Cắt lặng đầu và cuối dài hơn keep_s (giữ keep_s mỗi bên); không có tiếng thì giữ nguyên."""
    start, end = speech_bounds(wav, sr, 40.0)
    if end <= start:
        return wav
    keep = int(keep_s * sr)
    return wav[max(0, start - keep):min(len(wav), end + keep)]


@register(Stage.TTS, "f5tts_vi", venv="f5tts")
class F5TTSVi(AdapterBase):
    """F5-TTS tiếng Việt. Mặc định checkpoint hynt/F5-TTS-Vietnamese-ViVoice (kiến trúc F5TTS_Base)."""

    def __init__(self, ckpt_file: str, vocab_file: str, vocoder_local_path: str,
                 model_cfg: str = "F5TTS_Base", vocoder_name: str = "vocos",
                 nfe_step: int = 32, cfg_strength: float = 2.0, sway_sampling_coef: float = -1.0,
                 cross_fade_duration: float = 0.15, target_rms: float = 0.1, device: str = "auto",
                 normalize_text: bool = True, lowercase: bool = True,
                 sec_per_syllable: float = 0.22, duration_estimate: str = "syllables",
                 cpu_threads: int | None = None) -> None:
        if vocoder_name not in VOCODERS:
            raise AdapterError("INVALID_ADAPTER_PARAMS", f"f5tts_vi: vocoder_name chỉ nhận {VOCODERS}")
        if duration_estimate not in DURATION_ESTIMATES:
            raise AdapterError("INVALID_ADAPTER_PARAMS",
                               f"f5tts_vi: duration_estimate chỉ nhận {DURATION_ESTIMATES}")
        dev = str(device or "").strip().lower()
        if dev not in DEVICES and not (dev.startswith("cuda:") and dev[5:].isdigit()):
            raise AdapterError("INVALID_ADAPTER_PARAMS",
                               f"f5tts_vi: device phải là auto, cuda, cuda:N hoặc cpu: {device!r}")
        try:
            nfe, cfg_s, sway = int(nfe_step), float(cfg_strength), float(sway_sampling_coef)
            fade, rms, spsyl = float(cross_fade_duration), float(target_rms), float(sec_per_syllable)
            threads = None if cpu_threads is None else int(cpu_threads)
        except (TypeError, ValueError) as e:
            raise AdapterError("INVALID_ADAPTER_PARAMS", f"f5tts_vi: tham số số không hợp lệ: {e}") from e
        if threads is not None and threads < 1:
            raise AdapterError("INVALID_ADAPTER_PARAMS", f"f5tts_vi: cpu_threads phải >= 1: {cpu_threads!r}")
        if nfe < 1 or spsyl <= 0 or fade < 0 or rms <= 0:
            raise AdapterError("INVALID_ADAPTER_PARAMS",
                               "f5tts_vi: nfe_step >= 1, sec_per_syllable > 0, cross_fade_duration >= 0, "
                               "target_rms > 0")
        self.ckpt_file = str(ckpt_file)
        self.vocab_file = str(vocab_file)             # repo hynt: danh sách ký tự nằm trong file config.json
        self.vocoder_local_path = str(vocoder_local_path)  # thư mục cục bộ của charactr/vocos-mel-24khz
        self.model_cfg = str(model_cfg)
        self.vocoder_name = vocoder_name
        self.nfe_step = nfe                           # 32 mặc định; 16 nhanh hơn, kém hơn (oom_fallback)
        self.cfg_strength = cfg_s
        self.sway_sampling_coef = sway
        self.cross_fade_duration = fade
        self.target_rms = rms
        self.device = dev
        self.cpu_threads = threads                    # chỉ có tác dụng khi chạy CPU (docs/adr/0724)
        self.normalize_text = bool(normalize_text)
        self.lowercase = bool(lowercase)              # model card: 'Normalize to lowercase format'
        self.sec_per_syllable = spsyl                 # nên bằng duration.sec_per_syllable của khâu tts
        self.duration_estimate = duration_estimate
        on_gpu = dev != "cpu"                         # auto: coi như GPU (máy GPU là nơi chạy chính)
        self.capabilities = TTSCapabilities(
            languages=frozenset({"vi"}),
            sample_rate=SAMPLE_RATE,
            vram_gb=VRAM_GB if on_gpu else 0.0,
            needs_gpu=on_gpu,
            license="code MIT; checkpoint hynt CC-BY-NC-SA-4.0 (chỉ nghiên cứu)",
            clone=True,
            clone_per_line=True,                      # ref_text = lời gốc của chính câu
            needs_ref_text=True,
            duration_controls=frozenset({DC.NONE, DC.SPEED, DC.TOTAL_DURATION}),
            speed_range=SPEED_RANGE,
            max_ref_seconds=MAX_REF_SECONDS,
            seed_deterministic=True,
            notes=("fix_duration = mẫu + câu sinh, adapter tự cộng thời lượng mẫu. ref_text và văn bản sinh "
                   "chuẩn hoá giống nhau: NFC, chữ thường; normalize_vi chỉ cho phần tiếng Việt. Không đặt "
                   "thời lượng thì ước lượng theo âm tiết (duration_estimate) để tránh speed 0.3 của F5 và "
                   "sai số ước lượng theo byte khi mẫu là tiếng Anh/Trung."),
        )
        self._model: Any = None
        self._vocoder: Any = None
        self._vocab: set[str] = set()
        self._device: str = "cpu"
        self._loud_refs: dict[tuple[str, int, int], tuple[str, float]] = {}

    # ---- vòng đời ----

    def load(self) -> None:
        if self._model is None:
            self.wrap_load(self._load)  # lỗi nạp -> MODEL_LOAD_FAILED; OOM để dubcore.run đổi mã 10

    def _load(self) -> None:
        for what, path, is_dir in (("ckpt_file", self.ckpt_file, False),
                                   ("vocab_file", self.vocab_file, False),
                                   ("vocoder_local_path", self.vocoder_local_path, True)):
            ok = Path(path).is_dir() if is_dir else Path(path).is_file()
            if not ok:
                raise AdapterError("MODEL_LOAD_FAILED", f"f5tts_vi: không thấy {what} {path}")
        from f5_tts.infer.utils_infer import load_vocoder

        self._device = _resolve_device(self.device, self.cpu_threads)
        with open(self.vocab_file, encoding="utf-8") as f:  # đọc giống get_tokenizer(..., "custom")
            self._vocab = {line[:-1] if line.endswith("\n") else line for line in f}
        self._model = self._build_model()
        self._vocoder = load_vocoder(vocoder_name=self.vocoder_name, is_local=True,
                                     local_path=self.vocoder_local_path, device=self._device)

    def _build_model(self) -> Any:
        """Như f5_tts.infer.utils_infer.load_model + load_checkpoint(use_ema=True), nhưng đọc checkpoint bằng
        mmap trên CPU: file hynt có cả model_state_dict và optimizer (5,4 GB), chỉ cần ema_model_state_dict
        (1,35 GB fp32). Trọng số đổi sang fp16 trên GPU compute capability >= 7 như F5."""
        from importlib.resources import files

        import torch
        from f5_tts.infer import utils_infer as ui
        from f5_tts.model import CFM
        from f5_tts.model.utils import get_tokenizer
        from hydra.utils import get_class
        from omegaconf import OmegaConf

        cfg_path = files("f5_tts").joinpath(f"configs/{self.model_cfg}.yaml")
        if not cfg_path.is_file():
            raise AdapterError("MODEL_LOAD_FAILED", f"f5tts_vi: f5_tts không có cấu hình {self.model_cfg}")
        cfg = OmegaConf.load(str(cfg_path))
        model_cls = get_class(f"f5_tts.model.{cfg.model.backbone}")
        vocab_char_map, vocab_size = get_tokenizer(self.vocab_file, "custom")
        model = CFM(
            transformer=model_cls(**cfg.model.arch, text_num_embeds=vocab_size, mel_dim=ui.n_mel_channels),
            mel_spec_kwargs=dict(n_fft=ui.n_fft, hop_length=ui.hop_length, win_length=ui.win_length,
                                 n_mel_channels=ui.n_mel_channels, target_sample_rate=ui.target_sample_rate,
                                 mel_spec_type=self.vocoder_name),
            odeint_kwargs=dict(method=ui.ode_method),
            vocab_char_map=vocab_char_map,
        )
        if self.ckpt_file.endswith(".safetensors"):
            from safetensors.torch import load_file

            ema = load_file(self.ckpt_file, device="cpu")
        else:
            ckpt = torch.load(self.ckpt_file, map_location="cpu", weights_only=True, mmap=True)
            if not isinstance(ckpt, dict) or "ema_model_state_dict" not in ckpt:
                raise AdapterError("MODEL_LOAD_FAILED",
                                   f"f5tts_vi: {self.ckpt_file} không có ema_model_state_dict")
            ema = ckpt["ema_model_state_dict"]
        state = {k.replace("ema_model.", ""): v for k, v in ema.items() if k not in ("initted", "step")}
        for key in ("mel_spec.mel_stft.mel_scale.fb", "mel_spec.mel_stft.spectrogram.window"):
            state.pop(key, None)   # bản vá tương thích ngược của F5 (305e3ea)
        model.load_state_dict(state)
        del state, ema
        dtype = torch.float32
        if self._device.startswith("cuda") and torch.cuda.get_device_properties(self._device).major >= 7:
            dtype = torch.float16
        return model.to(dtype).to(self._device).eval()

    def unload(self) -> None:
        self._model = None
        self._vocoder = None
        self._drop_ref_cache()
        for path, _gain in self._loud_refs.values():
            try:
                os.unlink(path)
            except OSError:
                pass
        self._loud_refs.clear()
        free_cuda()

    def _audible_ref(self, path: Path) -> tuple[str, float]:
        """Mẫu giọng quá nhỏ (đỉnh dưới -20 dBFS) thì khuếch đại vào file tạm: preprocess_ref_audio_text cắt
        lặng bằng ngưỡng tuyệt đối -50/-42 dBFS nên mẫu nhỏ bị coi là lặng hết, F5 sinh ra NaN. F5 tự đưa độ
        to của câu sinh về RMS của mẫu (target_rms), khâu mix chuẩn hoá độ to sau.
        Trả (đường dẫn, dB đã cộng)."""
        import tempfile

        import numpy as np
        import soundfile as sf

        st = path.stat()
        key = (str(path.resolve()), st.st_size, st.st_mtime_ns)
        if key in self._loud_refs:
            return self._loud_refs[key]
        wav, sr = sf.read(str(path), dtype="float32", always_2d=True)
        mono = wav.mean(axis=1)
        peak = float(np.max(np.abs(mono))) if mono.size else 0.0
        if peak >= QUIET_REF_PEAK or peak <= 1e-6:
            return str(path), 0.0
        gain = REF_PEAK / peak
        fd, tmp = tempfile.mkstemp(prefix="f5tts_ref_", suffix=".wav")
        os.close(fd)
        sf.write(tmp, np.clip(mono * gain, -1.0, 1.0), sr, subtype="PCM_16")
        self._loud_refs[key] = (tmp, round(20 * math.log10(gain), 2))
        return self._loud_refs[key]

    @staticmethod
    def _drop_ref_cache() -> None:
        """Xoá file wav tạm mà preprocess_ref_audio_text giữ trong cache toàn cục của F5 (nằm ở TMPDIR)."""
        import sys

        ui = sys.modules.get("f5_tts.infer.utils_infer")
        if ui is None:
            return
        cache: dict[str, str] = getattr(ui, "_ref_audio_cache", {})
        for path in list(cache.values()):
            try:
                os.unlink(path)
            except OSError:
                pass
        cache.clear()

    # ---- sinh câu ----

    def synthesize(self, req: TTSRequest) -> TTSResult:
        if self._model is None:
            raise AdapterError("MODEL_NOT_LOADED", "gọi load() trước")
        if req.lang not in self.capabilities.languages:
            raise AdapterError("LANGUAGE_NOT_SUPPORTED", req.lang)
        if req.control not in self.capabilities.duration_controls:
            raise AdapterError("DURATION_CONTROL_UNSUPPORTED", req.control.value)
        if req.ref is None or not req.ref.text.strip():
            # Không để F5 tự gọi Whisper: tốn VRAM, nhận sai tiếng Trung/Việt, kết quả khó tái lập.
            raise AdapterError("REF_TEXT_REQUIRED", "f5tts_vi cần văn bản đúng của mẫu giọng")
        if not Path(req.ref.wav_path).is_file():
            raise AdapterError("TTS_FAILED", f"không đọc được mẫu giọng {req.ref.wav_path}")
        speed = 1.0
        if req.control is DC.SPEED:
            lo, hi = SPEED_RANGE
            if not lo - 1e-9 <= float(req.speed) <= hi + 1e-9:
                raise AdapterError("TTS_FAILED", f"speed {req.speed} ngoài khoảng {lo}..{hi}")
            speed = float(req.speed)
        if req.control is DC.TOTAL_DURATION and (req.target_duration is None or req.target_duration <= 0):
            raise AdapterError("INVALID_TARGET_DURATION", str(req.target_duration))
        gen_text = self._prep_text(req.text, req.lang)
        if not any(ch.isalnum() for ch in gen_text):
            raise AdapterError("EMPTY_AUDIO", f"không có chữ để đọc: {req.text[:60]!r}")

        import numpy as np
        import torchaudio
        from f5_tts.infer.utils_infer import chunk_text, infer_batch_process, preprocess_ref_audio_text
        from f5_tts.model.utils import convert_char_to_pinyin, seed_everything

        ref_path, ref_gain_db = self._audible_ref(Path(req.ref.wav_path))
        ref_audio, ref_text = preprocess_ref_audio_text(
            ref_path, self._prep_text(req.ref.text, req.ref.lang), show_info=_quiet)
        audio, ref_sr = torchaudio.load(ref_audio)     # mẫu SAU khi F5 cắt và thêm 50 ms lặng
        ref_sec = audio.shape[-1] / ref_sr
        ref_frames = _frames_24k(audio.shape[-1], ref_sr)
        if ref_sec < MIN_REF_SECONDS or float(audio.abs().max()) <= 1e-6:
            raise AdapterError("TTS_FAILED", f"mẫu giọng gần như không có tiếng ({ref_sec:.2f} s sau khi cắt "
                                             f"lặng): {req.ref.wav_path}")

        # Công thức chia đoạn của infer_process (utils_infer.py dòng 404-405).
        max_chars = int(len(ref_text.encode("utf-8")) / ref_sec * (CHUNK_SECONDS - ref_sec) * speed)
        chunks = [c for c in chunk_text(gen_text, max_chars=max(1, max_chars)) if c.strip()]
        if not chunks:
            raise AdapterError("EMPTY_AUDIO", f"không có chữ để đọc: {req.text[:60]!r}")
        fixes, short_fix, leads = self._chunk_fix_durations(chunks, ref_frames, req, speed)
        ref_tokens = convert_char_to_pinyin([ref_text])[0]  # chữ Hán -> pinyin như lúc F5 mã hoá
        oov = sum(1 for t in ref_tokens if t not in self._vocab) / max(1, len(ref_tokens))
        if oov > OOV_WARN_RATIO:
            log.warning("f5tts_vi: %.1f%% token của ref_text ngoài vocab (%s)", 100 * oov, req.ref.wav_path)

        if req.seed is not None:
            seed_everything(req.seed)
        waves = []
        lead_cut = 0
        for chunk, fix, lead in zip(chunks, fixes, leads):   # tuần tự: cùng seed cho cùng kết quả
            wave, sr, _ = next(infer_batch_process(
                (audio, ref_sr), ref_text, [chunk], self._model, self._vocoder,
                mel_spec_type=self.vocoder_name, progress=None, target_rms=self.target_rms,
                cross_fade_duration=self.cross_fade_duration, nfe_step=self.nfe_step,
                cfg_strength=self.cfg_strength, sway_sampling_coef=self.sway_sampling_coef, speed=speed,
                fix_duration=fix, device=self._device))
            if wave is None or len(wave) == 0:
                raise AdapterError("EMPTY_AUDIO", req.text[:60])
            wave = np.asarray(wave, dtype=np.float32).reshape(-1)
            if not np.all(np.isfinite(wave)):
                raise AdapterError("TTS_FAILED", f"F5 sinh ra NaN/Inf: {req.text[:60]!r}")
            if lead:
                start, end = speech_bounds(wave, SAMPLE_RATE, 40.0)
                cut = max(0, start - int(LEAD_KEEP_S * SAMPLE_RATE)) if end > start else 0
                lead_cut += cut
                wave = wave[cut:]
            waves.append(wave)
        fade = int(self.cross_fade_duration * SAMPLE_RATE)
        wav = waves[0] if len(waves) == 1 else _cross_fade_join(waves, fade)
        wav = np.clip(np.asarray(wav, dtype=np.float32), -1.0, 1.0)
        if req.control is not DC.TOTAL_DURATION:
            wav = _limit_edges(wav, SAMPLE_RATE, MAX_EDGE_SILENCE_S)   # TOTAL_DURATION giữ đúng độ dài đặt
        elif any(leads) and req.target_duration is not None:
            wav = _fit_length(wav, SAMPLE_RATE, round(req.target_duration * SAMPLE_RATE))
        if not np.any(np.abs(wav) > 1e-4):
            raise AdapterError("EMPTY_AUDIO", f"F5 sinh ra file lặng: {req.text[:60]!r}")
        write_wav(req.out_path, wav, SAMPLE_RATE)
        fix_meta = [None if f is None else round(f, 4) for f in fixes]
        return TTSResult(
            wav_path=Path(req.out_path), duration=len(wav) / SAMPLE_RATE, sample_rate=SAMPLE_RATE,
            control=req.control, speed=speed, target_duration=req.target_duration, seed=req.seed,
            meta={"adapter": self.name, "ref_seconds": round(ref_sec, 3), "ref_gain_db": ref_gain_db,
                  "fix_duration": fix_meta[0] if len(fix_meta) == 1 else fix_meta,
                  "short_text_fix": short_fix, "short_lead_chunks": sum(leads),
                  "lead_cut_s": round(lead_cut / SAMPLE_RATE, 3),
                  "n_chunks": len(chunks), "ref_oov_ratio": round(oov, 4),
                  "nfe_step": self.nfe_step, "ref_lang": req.ref.lang,
                  "cross_lingual": req.ref.lang != req.lang, "duration_estimate": self.duration_estimate})

    def _chunk_fix_durations(self, chunks: list[str], ref_frames: int, req: TTSRequest,
                             speed: float) -> tuple[list[float | None], bool, list[bool]]:
        """fix_duration (giây, gồm cả mẫu) cho từng đoạn, đặt sao cho int(fix × 93,75) - khung mẫu đúng bằng
        số khung muốn sinh. TOTAL_DURATION: tổng khung các đoạn trừ phần chồng cross-fade bằng đích. Không
        đặt thời lượng: theo duration_estimate; đoạn dưới 10 byte luôn tự đặt (tránh speed 0.3 của F5).
        Đoạn sinh dưới SHORT_GEN_S được nới thêm SHORT_LEAD_S (cờ lead: cắt lặng đầu sau khi sinh).
        Trả (fix_duration từng đoạn, có đoạn dưới 10 byte, cờ lead từng đoạn)."""
        fps = SAMPLE_RATE / HOP_LENGTH
        short_frames = round(SHORT_GEN_S * fps)
        lead_frames = round(SHORT_LEAD_S * fps)

        def fix_for(frames: int) -> tuple[float, bool]:
            frames = max(1, frames)
            if frames < short_frames:
                return (ref_frames + frames + lead_frames + 0.5) / fps, True
            return (ref_frames + frames + 0.5) / fps, False

        if req.control is DC.TOTAL_DURATION and req.target_duration is not None:
            overlap = int(self.cross_fade_duration * SAMPLE_RATE) * (len(chunks) - 1)
            total = round((req.target_duration * SAMPLE_RATE + overlap) / HOP_LENGTH)
            pairs = [fix_for(n) for n in _split_frames(total, [len(c.encode("utf-8")) for c in chunks])]
            return [p[0] for p in pairs], False, [p[1] for p in pairs]
        out: list[float | None] = []
        leads: list[bool] = []
        short = False
        for chunk in chunks:
            tiny = len(chunk.encode("utf-8")) < SHORT_TEXT_BYTES
            if self.duration_estimate == "syllables" or tiny:
                est = estimate_speech_seconds(chunk, self.sec_per_syllable, normalize=normalize_vi) / speed
                fix, lead = fix_for(round(est * fps))
                out.append(fix)
                leads.append(lead)
                short = short or tiny
            else:
                out.append(None)   # F5 tự ước lượng theo tỉ lệ byte của ref_text
                leads.append(False)
        return out, short, leads

    def _prep_text(self, text: str, lang: str) -> str:
        """Một cách chuẩn hoá cho cả ref_text và văn bản sinh (model card: chữ thường, giữ dấu câu)."""
        text = unicodedata.normalize("NFC", text).strip()
        if self.normalize_text and lang == "vi":
            text = normalize_vi(text)  # số, ngày, ký hiệu -> chữ (luỹ đẳng, khâu tts đã gọi một lần)
        return text.lower() if self.lowercase else text


__all__ = ["F5TTSVi"]
