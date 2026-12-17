"""Adapter align.whisperx_align: bước con của khâu asr, gắn mốc thời gian cho từng từ bằng phần căn mốc của
WhisperX (wav2vec2 CTC + forced alignment). Chạy trong venv "speech", cùng tiến trình với faster_whisper và
chỉ nạp model sau khi Whisper đã được giải phóng (run_asr gọi asr.unload() trước aligner.load()).

API đọc ngày 11/10/2026 trong wheel whisperx 3.8.6 (whisperx/alignment.py) của venv speech:
  load_align_model(language_code, device, model_name=None, model_dir=None, model_cache_only=False)
      -> (model, {"language", "dictionary", "type"}). Model mặc định: en WAV2VEC2_ASR_BASE_960H của
      torchaudio (file <model_dir>/wav2vec2_fairseq_base_ls960_asr_ls960.pth; THIẾU file thì torchaudio tự
      tải, nên adapter kiểm trước), zh jonatasgrosman/wav2vec2-large-xlsr-53-chinese-zh-cn qua transformers
      (cache_dir=model_dir, local_files_only=model_cache_only).
  align(transcript[{start, end, text}], model, metadata, audio[np.float32 16 kHz], device,
        interpolate_method="nearest", return_char_alignments=False, print_progress=False)
      -> {"segments": [{start, end, text, words[{word, start?, end?, score?}]}], "word_segments"}
      * Luôn tách câu bằng nltk punkt_tab (nltk_load, thiếu dữ liệu thì nltk.download qua mạng) rồi trả
        mỗi câu con một mục. Hợp đồng Aligner giữ nguyên số câu của ASR (một câu vào, một câu ra), nên
        adapter thay nltk_load bằng bộ tách "cả câu là một câu" trong lúc gọi (không cần punkt_tab, không gọi
        mạng).
      * zh nằm trong LANGUAGES_WITHOUT_SPACES: mỗi ký tự là một "từ"; adapter gom lại theo từ bằng jieba
        (docs/adr/0703). Ký tự không có trong từ điển model (số, ký hiệu) được căn bằng cột "wildcard".
      * Câu không căn được (không ký tự nào, backtrack lỗi) trả nguyên câu với words rỗng: adapter giữ
        words sẵn có của câu (mốc theo từ của Whisper) thay vì để trống.
      * align chỉ nhìn audio trong [start, end] của câu đưa vào: mốc câu của ASR cắt vào từ thì CTC buộc
        phải nhét từ vào cửa sổ hẹp đó. Adapter căn trong cửa sổ nới thêm tối đa PAD_S giây mỗi bên (không
        quá nửa khoảng trống tới câu kề) rồi chỉ NỚI mốc câu để chứa trọn các từ đã căn, không thu hẹp
        (docs/adr/0703).
"""

from __future__ import annotations

import contextlib
import logging
import math
import os
import unicodedata
from dataclasses import replace
from pathlib import Path
from typing import Any, Iterator, Sequence

from dubcore.core.interfaces import (
    AdapterBase,
    AdapterError,
    Capabilities,
    ProgressFn,
    Segment,
    Stage,
    Word,
    free_cuda,
)
from dubcore.core.registry import register

log = logging.getLogger(__name__)

LANGUAGES = frozenset({"en", "zh"})
SAMPLE_RATE = 16_000
INTERPOLATE_METHODS = ("nearest", "linear", "ignore")
# Model mặc định của WhisperX cho hai ngôn ngữ của hệ thống (DEFAULT_ALIGN_MODELS_TORCH/HF).
DEFAULT_MODELS = {"en": "WAV2VEC2_ASR_BASE_960H", "zh": "jonatasgrosman/wav2vec2-large-xlsr-53-chinese-zh-cn"}
TORCHAUDIO_FILES = {"WAV2VEC2_ASR_BASE_960H": "wav2vec2_fairseq_base_ls960_asr_ls960.pth"}
PAD_S = 1.0          # nới cửa sổ căn mốc tối đa mỗi bên (giây), không quá nửa khoảng trống tới câu kề


def align_windows(segments: Sequence[Segment], duration: float,
                  pad: float = PAD_S) -> list[tuple[float, float]]:
    """Cửa sổ căn mốc của từng câu (theo thứ tự vào): [start - đệm trái, end + đệm phải]. Đệm không quá `pad`
    giây và không quá nửa khoảng trống tới câu kề (xếp theo start), nên cửa sổ của hai câu kề nhau không chồng
    lên nhau; câu chồng câu khác thì không đệm phía đó. Kẹp trong [0, duration]."""
    n = len(segments)
    order = sorted(range(n), key=lambda i: (segments[i].start, segments[i].end))
    out: list[tuple[float, float]] = [(0.0, 0.0)] * n
    prev_end: float | None = None
    for k, i in enumerate(order):
        seg = segments[i]
        nxt = segments[order[k + 1]].start if k + 1 < n else None
        left = pad if prev_end is None else max(0.0, min(pad, (seg.start - prev_end) / 2))
        right = pad if nxt is None else max(0.0, min(pad, (nxt - seg.end) / 2))
        hi = seg.end + right
        out[i] = (max(0.0, seg.start - left), min(duration, hi) if duration > 0 else hi)
        prev_end = seg.end if prev_end is None else max(prev_end, seg.end)
    return out


class _WholeTextSplitter:
    """Thay bộ tách câu punkt của WhisperX: cả đoạn văn là một câu (giữ một câu ra cho một câu vào)."""

    @staticmethod
    def span_tokenize(text: str) -> list[tuple[int, int]]:
        return [(0, len(text))]


@contextlib.contextmanager
def _no_sentence_split(alignment_module: Any) -> Iterator[None]:
    original = alignment_module.nltk_load
    alignment_module.nltk_load = lambda *_a, **_k: _WholeTextSplitter()
    try:
        yield
    finally:
        alignment_module.nltk_load = original


def hf_cache_present(model_dir: Path, repo_id: str) -> bool:
    """Model HF đã có trong cache_dir (models--org--name/snapshots/<rev>/ có file)."""
    snaps = model_dir / f"models--{repo_id.replace('/', '--')}" / "snapshots"
    return snaps.is_dir() and any(p.is_dir() and any(p.iterdir()) for p in snaps.iterdir())


def _is_punct(text: str) -> bool:
    return all(unicodedata.category(ch)[0] in "PSZ" for ch in text)


def _is_word_char(ch: str) -> bool:
    return unicodedata.category(ch)[0] in "LN"


def fill_times(words: Sequence[dict[str, Any]], start: float, end: float) -> list[Word]:
    """Từ của WhisperX -> Word; từ thiếu mốc (không căn được) lấy mốc của từ liền trước (hoặc đầu câu),
    mốc kẹp trong [start, end] và không lùi."""
    out: list[Word] = []
    prev_end = start
    for w in words:
        text = str(w.get("word") or "").strip()
        if not text:
            continue
        ws = _finite(w.get("start"))
        we = _finite(w.get("end"))
        ws = prev_end if ws is None else ws
        we = ws if we is None else we
        ws = min(max(ws, start), end)
        we = min(max(we, ws), end)
        score = _finite(w.get("score"))
        out.append(Word(text=text, start=ws, end=we, score=score))
        prev_end = max(prev_end, we)
    return out


def group_cjk_words(chars: Sequence[Word], text: str, cut: Any = None) -> list[Word]:
    """Từng ký tự (căn mốc tiếng Trung của WhisperX) -> từ. cut(text) -> list token (mặc định jieba nếu có);
    không có bộ tách từ thì chuỗi chữ Latin/số liền nhau thành một từ, chữ Hán giữ từng chữ. Bỏ token chỉ là
    dấu câu. Ký tự lệch với bộ tách từ thì phần còn lại giữ theo ký tự."""
    chars = [c for c in chars if c.text.strip()]
    if not chars:
        return []
    tokens: list[str] | None = None
    if cut is not None:
        tokens = [t for t in cut(text) if t.strip()]
    if tokens is None:
        tokens = _latin_runs(text)
    out: list[Word] = []
    i = 0
    for tok in tokens:
        piece = [ch for ch in tok if not ch.isspace()]
        n = len(piece)
        group = chars[i:i + n]
        if len(group) < n or "".join(c.text for c in group) != "".join(piece):
            break
        i += n
        if _is_punct(tok.strip()):
            continue
        scores = [c.score for c in group if c.score is not None]
        out.append(Word(text="".join(piece), start=group[0].start, end=max(c.end for c in group),
                        score=sum(scores) / len(scores) if scores else None))
    out.extend(c for c in chars[i:] if not _is_punct(c.text))
    return out


def _latin_runs(text: str) -> list[str]:
    """Token khi không có jieba: chữ Hán từng chữ, chuỗi chữ Latin/số liền nhau một token, ký tự khác lẻ."""
    out: list[str] = []
    run = ""
    for ch in text:
        if ch.isspace():
            if run:
                out.append(run)
                run = ""
            continue
        if _is_word_char(ch) and ch.isascii():
            run += ch
            continue
        if run:
            out.append(run)
            run = ""
        out.append(ch)
    if run:
        out.append(run)
    return out


def _jieba_cut() -> Any:
    try:
        import jieba
    except ImportError:
        log.warning("whisperx_align: venv không có jieba, tiếng Trung giữ mốc theo ký tự")
        return None
    jieba.setLogLevel(logging.WARNING)
    return jieba.lcut


@register(Stage.ALIGN, "whisperx_align", venv="speech")
class WhisperXAligner(AdapterBase):
    """Căn mốc từng từ bằng wav2vec2 (model mặc định của WhisperX cho en, zh), đọc từ model_dir cục bộ."""

    def __init__(self, model_name: str | None = None, model_dir: str = "/data/models/whisperx_align",
                 model_cache_only: bool = True, return_char_alignments: bool = False, device: str = "cuda",
                 interpolate_method: str = "nearest", cpu_threads: int | None = None) -> None:
        problems: list[str] = []
        if model_name is not None and (not isinstance(model_name, str) or not model_name):
            problems.append(f"model_name phải là null hoặc tên model, nhận {model_name!r}")
        if not isinstance(model_dir, str) or not model_dir:
            problems.append(f"model_dir phải là đường dẫn thư mục, nhận {model_dir!r}")
        if not isinstance(model_cache_only, bool) or not isinstance(return_char_alignments, bool):
            problems.append("model_cache_only, return_char_alignments phải là true/false")
        if not isinstance(device, str) or not (device == "cpu" or device.startswith("cuda")):
            problems.append(f"device phải là cpu hoặc cuda[:n], nhận {device!r}")
        if interpolate_method not in INTERPOLATE_METHODS:
            problems.append(f"interpolate_method phải là một trong {INTERPOLATE_METHODS}")
        if cpu_threads is not None and (not isinstance(cpu_threads, int) or isinstance(cpu_threads, bool)
                                        or cpu_threads < 1):
            problems.append(f"cpu_threads phải là số nguyên >= 1 hoặc bỏ trống, nhận {cpu_threads!r}")
        if problems:
            raise AdapterError("INVALID_ADAPTER_PARAMS", "whisperx_align: " + "; ".join(problems))
        self.model_name = model_name
        self.model_dir = model_dir
        self.model_cache_only = model_cache_only
        self.return_char_alignments = return_char_alignments
        self.device = device
        self.interpolate_method = interpolate_method
        self.cpu_threads = cpu_threads            # chỉ có tác dụng khi chạy CPU (docs/adr/0705)
        gpu = device.startswith("cuda")
        self.capabilities = Capabilities(
            languages=LANGUAGES,
            sample_rate=None,
            vram_gb=1.5 if gpu else 0.0,     # ước tính: wav2vec2 large (zh) khoảng 1,2 GB fp32, chưa đo
            needs_gpu=gpu,
            license="whisperx BSD-2-Clause; giấy phép model wav2vec2 en, zh chưa kiểm chứng",
            notes=("Model căn mốc nạp theo ngôn ngữ ở lần align đầu tiên (load chỉ kiểm thư mục model). "
                   "Giữ nguyên số câu; căn trong cửa sổ nới tối đa 1 s mỗi bên rồi chỉ nới mốc câu cho chứa "
                   "trọn các từ; tiếng Trung gom ký tự thành từ bằng jieba."),
        )
        self._ready = False
        self._alignment: Any = None
        self._lang: str | None = None
        self._model: Any = None
        self._meta: dict[str, Any] | None = None
        self._cut: Any = None

    # ---- vòng đời ----

    def load(self) -> None:
        """Kiểm thư mục model và nạp thư viện. Model wav2vec2 phụ thuộc ngôn ngữ nên nạp ở align()."""
        if not self._ready:
            self.wrap_load(self._load)

    def _load(self) -> None:
        root = Path(self.model_dir)
        if not root.is_dir():
            raise AdapterError("MODEL_LOAD_FAILED",
                               f"whisperx_align: không có thư mục model {root} "
                               "(tải bằng scripts/fetch_models.py)")
        present = [lang for lang in sorted(LANGUAGES) if self._model_present(lang)]
        if not present:
            raise AdapterError("MODEL_LOAD_FAILED",
                               f"whisperx_align: {root} không có model căn mốc nào cho {sorted(LANGUAGES)}")
        if self.model_cache_only:
            os.environ.setdefault("HF_HUB_OFFLINE", "1")   # không gọi mạng (canon mục 18)
        import torch
        from whisperx import alignment

        if self.device.startswith("cuda") and not torch.cuda.is_available():
            raise AdapterError("MODEL_LOAD_FAILED",
                               f"whisperx_align: device {self.device} nhưng máy không có CUDA")
        if self.device == "cpu" and self.cpu_threads:
            torch.set_num_threads(self.cpu_threads)   # mỗi khâu một tiến trình: không ảnh hưởng khâu khác
        self._alignment = alignment
        self._cut = _jieba_cut()
        self._ready = True

    def unload(self) -> None:
        self._model = None
        self._meta = None
        self._lang = None
        self._ready = False
        free_cuda()

    def _name_for(self, lang: str) -> str:
        return self.model_name or DEFAULT_MODELS[lang]

    def _model_present(self, lang: str) -> bool:
        if not self.model_cache_only:
            return True
        name = self._name_for(lang)
        root = Path(self.model_dir)
        if name in TORCHAUDIO_FILES:
            return (root / TORCHAUDIO_FILES[name]).is_file()
        if name.isupper():          # bundle torchaudio khác: tên file không biết trước
            return any(root.glob("*.pth"))
        return hf_cache_present(root, name)

    def _model_for(self, lang: str) -> tuple[Any, dict[str, Any]]:
        if self._lang == lang and self._model is not None and self._meta is not None:
            return self._model, self._meta
        self._model = None
        self._meta = None
        free_cuda()
        if not self._model_present(lang):
            raise AdapterError("MODEL_LOAD_FAILED",
                               f"whisperx_align: thiếu model căn mốc {self._name_for(lang)} "
                               f"trong {self.model_dir}")
        try:
            model, meta = self._alignment.load_align_model(
                lang, self.device, model_name=self.model_name, model_dir=self.model_dir,
                model_cache_only=self.model_cache_only)
        except Exception as e:
            if type(e).__name__ == "OutOfMemoryError" or "CUDA out of memory" in str(e):
                raise
            raise AdapterError("MODEL_LOAD_FAILED",
                               f"whisperx_align: không nạp được model {self._name_for(lang)}: {e}") from e
        model.eval()
        self._model, self._meta, self._lang = model, meta, lang
        return model, meta

    # ---- căn mốc ----

    def align(self, audio: Path, segments: list[Segment], language: str,
              progress: ProgressFn) -> list[Segment]:
        if not self._ready:
            raise AdapterError("MODEL_NOT_LOADED", "gọi load() trước")
        if language not in self.capabilities.languages:
            raise AdapterError("LANGUAGE_NOT_SUPPORTED", f"whisperx_align không căn mốc được {language}",
                               detected_lang=language)
        if not segments:
            return []
        samples = self._read_audio(Path(audio))
        model, meta = self._model_for(language)
        duration = len(samples) / SAMPLE_RATE
        windows = align_windows(segments, duration)
        out: list[Segment] = []
        failed = 0
        for i, (seg, (lo, hi)) in enumerate(zip(segments, windows), start=1):
            words = self._align_one(seg, lo, hi, samples, duration, model, meta, language)
            if words:
                # Chỉ nới mốc câu cho chứa trọn các từ đã căn (mốc của ASR có thể cắt vào từ), không thu hẹp.
                start = min(float(seg.start), min(w.start for w in words))
                end = max(float(seg.end), max(w.end for w in words))
                out.append(replace(seg, start=start, end=end, words=words))
            else:
                failed += 1
                out.append(replace(seg, words=list(seg.words or [])))   # giữ mốc từ của Whisper nếu có
            progress(i / len(segments), f"Đã căn mốc {i}/{len(segments)} câu")
        if failed:
            log.warning("whisperx_align: %d/%d câu không căn mốc được, giữ mốc từ sẵn có", failed,
                        len(segments))
        return out

    def _read_audio(self, path: Path) -> Any:
        import numpy as np
        import soundfile as sf

        if not path.is_file():
            raise AdapterError("FFMPEG_FAILED", f"whisperx_align: không có file audio {path}")
        wav, sr = sf.read(str(path), dtype="float32", always_2d=True)
        mono = wav.mean(axis=1).astype(np.float32)
        if sr != SAMPLE_RATE:
            import torch
            import torchaudio.functional as F

            mono = F.resample(torch.from_numpy(mono), sr, SAMPLE_RATE).numpy().astype(np.float32)
        return mono

    def _align_one(self, seg: Segment, lo: float, hi: float, samples: Any, duration: float, model: Any,
                   meta: dict[str, Any], language: str) -> list[Word]:
        """Từ của một câu, căn trong cửa sổ [lo, hi] (đã nới quanh mốc câu); [] nếu không căn được."""
        text = (seg.text or "").strip()
        hi = min(hi, duration)
        if not text or seg.start >= duration or seg.end <= seg.start or hi <= lo:
            return []
        transcript = [{"start": float(lo), "end": float(hi), "text": text}]
        with _no_sentence_split(self._alignment):
            result = self._alignment.align(transcript, model, meta, samples, self.device,
                                           interpolate_method=self.interpolate_method,
                                           return_char_alignments=self.return_char_alignments,
                                           print_progress=False)
        raw: list[dict[str, Any]] = []
        for sub in result.get("segments") or []:
            raw.extend(w for w in sub.get("words") or [] if isinstance(w, dict))
        if not raw or all(_finite(w.get("start")) is None for w in raw):
            return []
        words = fill_times(raw, float(lo), float(hi))
        if language == "zh":
            words = group_cjk_words(words, text, self._cut)
        return words


def _finite(x: Any) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


__all__ = ["WhisperXAligner", "align_windows", "fill_times", "group_cjk_words", "hf_cache_present"]
