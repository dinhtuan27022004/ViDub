"""Adapter tts.vixtts: viXTTS (capleaf/viXTTS, XTTS-v2.0.3 fine-tune tiếng Việt) trên fork thinhlpg/TTS 0.1.1.

Chạy trong venv "xtts" (envs/xtts, Python 3.11 theo docs/adr/0405). Theo mục viXTTS của "Adapter dự kiến" và
vixtts_demo.py của tác giả:
  XttsConfig().load_json(config.json); Xtts.init_from_config(cfg);
  model.load_checkpoint(cfg, checkpoint_dir=..., use_deepspeed=False): đọc model.pth, vocab.json và
      speakers_xtts.pth trong checkpoint_dir (thiếu vocab.json thì fork lặng lẽ giữ tokenizer gốc, nên adapter
      tự kiểm đủ file trước);
  get_conditioning_latents(audio_path, gpt_cond_len, gpt_cond_chunk_len, max_ref_length, sound_norm_refs)
      -> (gpt_cond_latent, speaker_embedding): clone từ file mẫu, không cần văn bản của mẫu;
  inference(text, language, gpt_cond_latent, speaker_embedding, temperature, length_penalty,
      repetition_penalty, top_k, top_p, speed, enable_text_splitting) -> {"wav": 24 kHz}; speed nội suy
      latent GPT theo length_scale = 1 / speed (TTS/tts/models/xtts.py dòng 503-522);
      văn bản tự đổi chữ thường.
Như demo: chuẩn hoá bằng vinorm (TTSnorm(text, unknown=False, lower=False, rule=True) rồi sửa dấu câu thừa),
tách câu, sinh từng câu, câu dưới 10 từ cắt đuôi theo calculate_keep_len (README: câu ngắn có tiếng thừa
ở cuối); ngưỡng cắt chia cho speed (mục "Điều khiển thời lượng"). device "auto" (mặc định) chọn cuda nếu có;
"cpu" thì capabilities không đòi GPU, cpu_threads giới hạn số luồng torch (docs/adr/0724). Khác demo, ghi ở
docs/adr/0751.
"""

from __future__ import annotations

import fcntl
import logging
import os
import re
import shutil
import subprocess
import tempfile
import unicodedata
from collections import OrderedDict
from pathlib import Path
from typing import Any

from dubcore.core.audio_utils import speech_bounds, write_wav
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

SAMPLE_RATE = 24_000             # output_sample_rate trong config.json của viXTTS
SPEED_RANGE = (0.7, 1.5)         # tự đặt: ngoài khoảng này nội suy latent làm méo giọng rõ
DEVICES = ("auto", "cuda", "cpu")   # và cuda:N
VRAM_GB = 4.0                    # README vixtts-demo: GPU tối thiểu 4 GB; số đo ở docs/adr/0751
MAX_EDGE_SILENCE_S = 0.2         # lặng đầu, cuối tối đa giữ lại trong file adapter ghi
LATENT_CACHE = 64                # số mẫu giọng giữ latent trong bộ nhớ (một job có vài nhân vật)
REQUIRED_FILES = ("config.json", "model.pth", "vocab.json")
VINORM_TIMEOUT_S = 30.0
# calculate_keep_len của vixtts_demo.py (mẫu ở 24 kHz): dưới 5 từ 15000 mẫu/từ, 5-9 từ 13000 mẫu/từ, cộng
# 2000 mẫu mỗi dấu . ! ? ,; từ 10 từ trở lên không cắt.
KEEP_LEN_RULES = ((5, 15_000), (10, 13_000))
KEEP_LEN_PUNCT = 2_000
_SENTENCE_END = re.compile(r"(?<=[.!?…])\s+")
_WORD = re.compile(r"\w", re.UNICODE)


def _resolve_device(device: str, cpu_threads: int | None) -> str:
    """"auto": cuda nếu torch thấy GPU, không thì cpu. Chạy CPU mà có cpu_threads thì giới hạn số luồng torch
    (docs/adr/0724). Chỉ gọi trong load()."""
    import torch

    if device == "auto":
        device = "cuda" if torch.cuda.is_available() else "cpu"
    elif device.startswith("cuda") and not torch.cuda.is_available():
        raise AdapterError("MODEL_LOAD_FAILED", f"vixtts: device {device} nhưng không có CUDA")
    if device == "cpu" and cpu_threads:
        torch.set_num_threads(cpu_threads)
    return device


def keep_len(sentence: str, speed: float = 1.0) -> int | None:
    """Số mẫu (24 kHz) giữ lại của câu ngắn theo calculate_keep_len của demo, chia cho speed;
    None = giữ hết."""
    words = len(sentence.split())
    punct = sum(sentence.count(c) for c in ".!?,")
    for limit, per_word in KEEP_LEN_RULES:
        if words < limit:
            return int((per_word * words + KEEP_LEN_PUNCT * punct) / max(speed, 1e-3))
    return None


def fix_vinorm_punct(text: str) -> str:
    """Sửa dấu câu mà TTSnorm thêm vào, như normalize_vietnamese_text của demo: "..", "!.", "?.", " .",
    " ,", bỏ dấu nháy. Không thay "AI" -> "Ây Ai" như demo (thay cả trong chữ hoa như "HAI")."""
    for old, new in (("..", "."), ("!.", "!"), ("?.", "?"), (" .", "."), (" ,", ","), ('"', ""), ("'", "")):
        text = text.replace(old, new)
    return re.sub(r"\s+", " ", text).strip()


def split_sentences(text: str) -> list[str]:
    """Tách câu sau dấu . ! ? … (thay nltk.sent_tokenize của demo); bỏ câu không có chữ."""
    return [s.strip() for s in _SENTENCE_END.split(text) if _WORD.search(s)]


class _Vinorm:
    """Gọi chương trình main của gói vinorm 2.0.7 trong thư mục làm việc riêng.

    vinorm.TTSnorm ghi input.txt, output.txt vào chính thư mục gói (venv dùng chung, file hardlink với cache
    uv, hai tiến trình chạy cùng lúc ghi đè nhau). Ở đây chương trình chạy với cwd là thư mục tạm có liên kết
    tới từ điển Dict, Mapping, RegexRule của gói; cờ giống TTSnorm(unknown=False, lower=False, rule=True)."""

    def __init__(self) -> None:
        import importlib.util

        spec = importlib.util.find_spec("vinorm")
        if spec is None or not spec.submodule_search_locations:
            raise AdapterError("MODEL_LOAD_FAILED", "vixtts: venv thiếu gói vinorm")
        self.pkg = Path(list(spec.submodule_search_locations)[0])
        self.exe = self.pkg / "main"
        if not os.access(self.exe, os.X_OK):
            raise AdapterError("MODEL_LOAD_FAILED", f"vixtts: không chạy được {self.exe}")
        self.workdir = Path(tempfile.mkdtemp(prefix="vixtts_vinorm_"))
        for name in ("Dict", "Mapping", "RegexRule"):
            os.symlink(self.pkg / name, self.workdir / name)
        self.env = {**os.environ, "LD_LIBRARY_PATH": str(self.pkg / "lib")}

    def __call__(self, text: str) -> str:
        inp, out = self.workdir / "input.txt", self.workdir / "output.txt"
        with open(self.workdir / ".lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            inp.write_text(text, encoding="utf-8")
            out.unlink(missing_ok=True)
            try:
                subprocess.run([str(self.exe), "-rule"], cwd=self.workdir, env=self.env, check=True,
                               stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=VINORM_TIMEOUT_S)
            except (OSError, subprocess.SubprocessError) as e:
                raise AdapterError("TTS_FAILED", f"vinorm lỗi: {e}") from e
            raw = out.read_text(encoding="utf-8")
        return " ".join(f"{s}." for s in raw.split("#line#") if s.strip())

    def close(self) -> None:
        shutil.rmtree(self.workdir, ignore_errors=True)


@register(Stage.TTS, "vixtts", venv="xtts")
class ViXTTS(AdapterBase):
    """viXTTS: XTTS-v2 fine-tune tiếng Việt, clone giọng chỉ từ file mẫu, núm duy nhất là speed."""

    def __init__(self, checkpoint_dir: str, language: str = "vi", temperature: float = 0.3, top_k: int = 30,
                 top_p: float = 0.85, repetition_penalty: float = 10.0, length_penalty: float = 1.0,
                 enable_text_splitting: bool = True, device: str = "auto", use_vinorm: bool = True,
                 trim_short_tail: bool = True, cpu_threads: int | None = None) -> None:
        if language != "vi":
            raise AdapterError("INVALID_ADAPTER_PARAMS", "vixtts: language chỉ nhận 'vi'")
        dev = str(device or "").strip().lower()
        if dev not in DEVICES and not (dev.startswith("cuda:") and dev[5:].isdigit()):
            raise AdapterError("INVALID_ADAPTER_PARAMS",
                               f"vixtts: device phải là auto, cuda, cuda:N hoặc cpu: {device!r}")
        try:
            temp, k, p = float(temperature), int(top_k), float(top_p)
            rep, lenp = float(repetition_penalty), float(length_penalty)
            threads = None if cpu_threads is None else int(cpu_threads)
        except (TypeError, ValueError) as e:
            raise AdapterError("INVALID_ADAPTER_PARAMS", f"vixtts: tham số số không hợp lệ: {e}") from e
        if threads is not None and threads < 1:
            raise AdapterError("INVALID_ADAPTER_PARAMS", f"vixtts: cpu_threads phải >= 1: {cpu_threads!r}")
        if not 0 < temp <= 2 or k < 1 or not 0 < p <= 1 or rep <= 0:
            raise AdapterError("INVALID_ADAPTER_PARAMS", "vixtts: 0 < temperature <= 2, top_k >= 1, "
                                                         "0 < top_p <= 1, repetition_penalty > 0")
        self.checkpoint_dir = str(checkpoint_dir)
        self.language = language
        self.temperature = temp
        self.top_k = k
        self.top_p = p
        self.repetition_penalty = rep
        self.length_penalty = lenp
        self.enable_text_splitting = bool(enable_text_splitting)
        self.device = dev
        self.cpu_threads = threads                    # chỉ có tác dụng khi chạy CPU (docs/adr/0724)
        self.use_vinorm = bool(use_vinorm)
        self.trim_short_tail = bool(trim_short_tail)
        on_gpu = dev != "cpu"                         # auto: coi như GPU (máy GPU là nơi chạy chính)
        self.capabilities = TTSCapabilities(
            languages=frozenset({"vi"}),
            sample_rate=SAMPLE_RATE,
            vram_gb=VRAM_GB if on_gpu else 0.0,
            needs_gpu=on_gpu,
            license="Coqui Public Model License (phi thương mại)",
            clone=True,
            clone_per_line=True,                      # chỉ cần file mẫu, mẫu theo từng câu dùng được
            needs_ref_text=False,
            duration_controls=frozenset({DC.NONE, DC.SPEED}),
            speed_range=SPEED_RANGE,
            max_ref_seconds=10.0,                     # max_ref_len trong config.json của viXTTS
            seed_deterministic=True,
            notes=("Chỉ chỉnh tốc độ (speed nội suy latent GPT), không đặt thẳng được độ dài. Văn bản: "
                   "normalize_vi rồi vinorm như demo; câu dưới 10 từ cắt đuôi theo calculate_keep_len / "
                   "speed."),
        )
        self._model: Any = None
        self._config: Any = None
        self._device = "cpu"
        self._vinorm: _Vinorm | None = None
        self._latents: OrderedDict[tuple[str, int, int], tuple[Any, Any]] = OrderedDict()

    # ---- vòng đời ----

    def load(self) -> None:
        if self._model is None:
            self.wrap_load(self._load)

    def _load(self) -> None:
        root = Path(self.checkpoint_dir)
        missing = [name for name in REQUIRED_FILES if not (root / name).is_file()]
        if missing:
            raise AdapterError("MODEL_LOAD_FAILED", f"vixtts: thiếu {', '.join(missing)} trong {root}")
        from TTS.tts.configs.xtts_config import XttsConfig
        from TTS.tts.models.xtts import Xtts

        self._device = _resolve_device(self.device, self.cpu_threads)
        config = XttsConfig()
        config.load_json(str(root / "config.json"))
        model = Xtts.init_from_config(config)
        # eval=True đã đặt chế độ suy luận cho GPT và HiFiGAN. Không gọi model.eval(): Xtts.eval() của fork
        # dựng lại GPT suy luận (bỏ kv_cache trong config) và trả None thay vì self.
        model.load_checkpoint(config, checkpoint_dir=str(root), use_deepspeed=False, eval=True)
        model.to(self._device)
        self._model = model
        self._config = config
        if self.use_vinorm and self._vinorm is None:
            self._vinorm = _Vinorm()

    def unload(self) -> None:
        self._model = None
        self._config = None
        self._latents.clear()
        if self._vinorm is not None:
            self._vinorm.close()
            self._vinorm = None
        free_cuda()

    # ---- sinh câu ----

    def synthesize(self, req: TTSRequest) -> TTSResult:
        if self._model is None:
            raise AdapterError("MODEL_NOT_LOADED", "gọi load() trước")
        if req.lang not in self.capabilities.languages:
            raise AdapterError("LANGUAGE_NOT_SUPPORTED", req.lang)
        if req.control not in self.capabilities.duration_controls:
            raise AdapterError("DURATION_CONTROL_UNSUPPORTED", req.control.value)
        if req.ref is None:
            raise AdapterError("TTS_FAILED", "vixtts cần file mẫu giọng (ref)")
        ref_path = Path(req.ref.wav_path)
        if not ref_path.is_file():
            raise AdapterError("TTS_FAILED", f"không đọc được mẫu giọng {ref_path}")
        speed = 1.0
        if req.control is DC.SPEED:
            lo, hi = SPEED_RANGE
            if not lo - 1e-9 <= float(req.speed) <= hi + 1e-9:
                raise AdapterError("TTS_FAILED", f"speed {req.speed} ngoài khoảng {lo}..{hi}")
            speed = float(req.speed)
        text = self._prep_text(req.text)
        sentences = split_sentences(text)
        if not sentences:
            raise AdapterError("EMPTY_AUDIO", f"không có chữ để đọc: {req.text[:60]!r}")

        import numpy as np

        if req.seed is not None:
            self._seed(req.seed)
        gpt_cond_latent, speaker_embedding = self._conditioning(ref_path)
        pieces = []
        cut = 0
        for sentence in sentences:
            try:
                out = self._model.inference(
                    text=sentence, language=self.language, gpt_cond_latent=gpt_cond_latent,
                    speaker_embedding=speaker_embedding, temperature=self.temperature,
                    length_penalty=self.length_penalty, repetition_penalty=self.repetition_penalty,
                    top_k=self.top_k, top_p=self.top_p, speed=speed,
                    enable_text_splitting=self.enable_text_splitting)
            except AssertionError as e:   # quá 400 token văn bản (enable_text_splitting=False)
                raise AdapterError("TTS_FAILED", f"câu quá dài cho XTTS: {e}") from e
            wav = np.asarray(out["wav"], dtype=np.float32).reshape(-1)
            if not np.all(np.isfinite(wav)):
                raise AdapterError("TTS_FAILED", f"XTTS sinh ra NaN/Inf: {sentence[:60]!r}")
            limit = keep_len(sentence, speed) if self.trim_short_tail else None
            if limit is not None and len(wav) > limit:
                cut += len(wav) - limit
                wav = wav[:limit]
            pieces.append(wav)
        wav = np.clip(np.concatenate(pieces), -1.0, 1.0)
        start, end = speech_bounds(wav, SAMPLE_RATE, 40.0)
        if end <= start:
            raise AdapterError("EMPTY_AUDIO", f"XTTS sinh ra file lặng: {req.text[:60]!r}")
        keep = int(MAX_EDGE_SILENCE_S * SAMPLE_RATE)
        wav = wav[max(0, start - keep):min(len(wav), end + keep)]
        write_wav(req.out_path, wav, SAMPLE_RATE)
        return TTSResult(
            wav_path=Path(req.out_path), duration=len(wav) / SAMPLE_RATE, sample_rate=SAMPLE_RATE,
            control=req.control, speed=speed, target_duration=req.target_duration, seed=req.seed,
            meta={"adapter": self.name, "n_sentences": len(sentences),
                  "tail_cut_s": round(cut / SAMPLE_RATE, 3),
                  "vinorm": self._vinorm is not None, "ref_lang": req.ref.lang,
                  "cross_lingual": req.ref.lang != req.lang})

    def _conditioning(self, path: Path) -> tuple[Any, Any]:
        """(gpt_cond_latent, speaker_embedding) của file mẫu, nhớ theo (đường dẫn, cỡ, mtime)."""
        st = path.stat()
        key = (str(path.resolve()), st.st_size, st.st_mtime_ns)
        hit = self._latents.get(key)
        if hit is not None:
            self._latents.move_to_end(key)
            return hit
        cfg = self._config
        try:
            latents = self._model.get_conditioning_latents(
                audio_path=str(path), gpt_cond_len=cfg.gpt_cond_len,
                gpt_cond_chunk_len=cfg.gpt_cond_chunk_len,
                max_ref_length=cfg.max_ref_len, sound_norm_refs=cfg.sound_norm_refs)
        except RuntimeError as e:
            if type(e).__name__ == "OutOfMemoryError" or "out of memory" in str(e):
                raise
            # mẫu quá ngắn: mọi khung < 0,33 s bị bỏ, torch.stack([]) lỗi
            raise AdapterError("TTS_FAILED", f"không rút được đặc trưng giọng từ {path}: {e}") from e
        self._latents[key] = latents
        while len(self._latents) > LATENT_CACHE:
            self._latents.popitem(last=False)
        return latents

    @staticmethod
    def _seed(seed: int) -> None:
        import random

        import numpy as np
        import torch

        random.seed(seed)
        np.random.seed(seed % (2**32))
        torch.manual_seed(seed)
        if torch.cuda.is_available():
            torch.cuda.manual_seed_all(seed)

    def _prep_text(self, text: str) -> str:
        """NFC + normalize_vi (luỹ đẳng, khâu tts đã gọi), rồi vinorm như demo nếu bật; XTTS tự đổi chữ
        thường trong inference."""
        text = normalize_vi(unicodedata.normalize("NFC", text).strip())
        if self._vinorm is not None and text:
            text = fix_vinorm_punct(self._vinorm(text))
        return unicodedata.normalize("NFC", text)


__all__ = ["ViXTTS", "fix_vinorm_punct", "keep_len", "split_sentences"]
