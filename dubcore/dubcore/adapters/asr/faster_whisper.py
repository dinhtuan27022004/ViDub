"""Adapter asr.faster_whisper: chép lời tiếng Anh và tiếng Trung bằng Whisper (bản CTranslate2 của SYSTRAN),
chạy trong venv "speech" chung với whisperx_align và pyannote.

API đọc ngày 11/10/2026 trong wheel faster-whisper 1.2.1 (faster_whisper/transcribe.py) của venv speech:
  WhisperModel(model_size_or_path, device="auto", device_index=0, compute_type="default", cpu_threads=0, ...)
      đường dẫn thư mục cục bộ (model.bin, config.json, tokenizer.json) thì không gọi mạng; chuỗi không phải
      thư mục bị hiểu là tên model và tải từ HF, nên adapter tự kiểm thư mục trước.
  BatchedInferencePipeline(model).transcribe(audio, language=None, beam_size=5, word_timestamps=False,
      vad_filter=True, batch_size=8, without_timestamps=True, language_detection_segments=1,
      language_detection_threshold=0.5, ...) -> (generator Segment, TranscriptionInfo)
      * Nhận ngôn ngữ chạy NGAY trong transcribe() (trước khi duyệt generator) trên đặc trưng của các vùng
        có tiếng sau VAD: info.language, info.language_probability.
      * VAD Silero gom vùng có tiếng thành khối tối đa 30 s; without_timestamps=True thì mỗi khối ra MỘT câu
        (có thể gồm nhiều câu nói), nên adapter đặt without_timestamps=False để Whisper tự chia câu theo
        token mốc thời gian (docs/adr/0702).
      * avg_logprob và no_speech_prob tính cho cả khối (mọi câu trong khối cùng giá trị); words có
        probability riêng từng từ. Ngưỡng no_speech/log_prob không được áp ở chế độ theo lô (mục "Unused
        Arguments"), adapter tự lọc câu ảo giác theo đúng quy tắc của Whisper.
      * Mỗi cửa sổ chỉ giải mã một lần: câu cuối cửa sổ không có token mốc kết thúc bị bỏ
        (_split_segments_by_timestamps "ignore the unfinished segment"; chế độ tuần tự thì seek tới mốc đó
        và giải mã lại). Với VAD, cửa sổ là các vùng có tiếng gộp tới 30 s, mỗi vùng đệm 400 ms ở hai đầu
        nên Whisper gần như luôn đóng câu. vad_filter=False thì thư viện không tự chia audio dài
        (RuntimeError "No clip timestamps found"), còn cửa sổ 30 s cố định làm rơi câu vắt qua mép cửa sổ,
        nên adapter dùng WhisperModel.transcribe tuần tự (seek đúng, ngưỡng no_speech/log_prob có hiệu lực).
      Đo trên clip_30s_en (faster-whisper-small, CPU): câu cuối của khối VAD vẫn bị rơi khi Whisper kết thúc
      bằng EOT mà không có token mốc đóng câu. Adapter chạy lại VAD (cùng VadOptions mặc định của chế độ
      theo lô, rẻ) để tìm vùng có tiếng không câu nào phủ và chép lại riêng từng vùng đó bằng
      WhisperModel.transcribe tuần tự (seek đúng, có ngưỡng no_speech) (docs/adr/0706).
  CPU lai (P-core + E-core, ví dụ Intel Core Ultra 7 265KF của máy dev): kết quả int8 của CTranslate2 khác
      nhau theo loại nhân chạy phép nhân ma trận (float32 và căn mốc torch thì không), nên khi luồng rơi lúc
      vào P-core lúc vào E-core thì chạy lại cho mốc câu khác vài chục ms. Adapter ghim tiến trình vào P-core
      khi chạy int8 trên CPU lai (docs/adr/0707).
  WhisperModel(cpu_threads=0) dùng 4 luồng CTranslate2 (hoặc OMP_NUM_THREADS) khi chạy CPU.
  ctranslate2 báo hết VRAM bằng RuntimeError "CUDA failed with error out of memory" (không phải
  torch.cuda.OutOfMemoryError): adapter đổi sang AdapterError GPU_OUT_OF_MEMORY để dubcore.run trả mã 10.
  docs/dev/envs.md: import torch trước faster_whisper để ctranslate2 dùng cuBLAS/cuDNN 12.8 của wheel nvidia.
"""

from __future__ import annotations

import logging
import math
import os
from dataclasses import replace
from pathlib import Path
from typing import Any

from dubcore.core.interfaces import (
    AdapterBase,
    AdapterError,
    AsrResult,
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
COMPUTE_TYPES = frozenset({"default", "auto", "int8", "int8_float16", "int8_float32", "int8_bfloat16",
                           "int16", "float16", "bfloat16", "float32"})
MODEL_FILES = ("model.bin", "config.json")
# Quy tắc bỏ câu im lặng/ảo giác của Whisper (transcribe.py, chế độ tuần tự): no_speech_prob > 0,6 mà
# avg_logprob < -1,0. Chế độ theo lô không áp, adapter áp lại.
NO_SPEECH_THRESHOLD = 0.6
LOG_PROB_THRESHOLD = -1.0
LANG_DETECTION_SEGMENTS = 4      # thử tối đa 4 cửa sổ 30 s khi cửa sổ đầu chưa chắc (ngưỡng 0,5)
# Vùng có tiếng (theo VAD) không câu nào phủ, dài từ RECOVER_MIN_S giây, được chép lại tuần tự
# (docs/adr/0706). Câu đã có coi như phủ thêm RECOVER_COVER_PAD_S mỗi bên (VAD đệm 400 ms quanh lời nói);
# lát cắt đưa vào Whisper rộng thêm RECOVER_SLICE_PAD_S mỗi bên.
RECOVER_MIN_S = 0.8
RECOVER_COVER_PAD_S = 0.4
RECOVER_SLICE_PAD_S = 0.2
RECOVER_MERGE_GAP_S = 0.5
# CPU lai của Intel (Alder Lake trở đi) liệt kê nhân hiệu năng ở đây; máy không phải CPU lai thì không có
# file này.
PCORE_CPULIST = Path("/sys/devices/cpu_core/cpus")
# Kiểu tính không cần ghim nhân: số thực trên CPU cho cùng kết quả ở mọi loại nhân (đo, docs/adr/0707).
FLOAT_COMPUTE_TYPES = frozenset({"float32", "float16", "bfloat16", "default"})
_OOM_MARKERS = ("out of memory", "CUBLAS_STATUS_ALLOC_FAILED", "CUDNN_STATUS_ALLOC_FAILED")


def is_ct2_oom(exc: BaseException) -> bool:
    """Lỗi hết bộ nhớ GPU của ctranslate2 (RuntimeError thường, không phải lớp OOM của torch)."""
    msg = str(exc)
    return isinstance(exc, (RuntimeError, MemoryError)) and any(m in msg for m in _OOM_MARKERS)


def segment_confidence(words: list[Word], avg_logprob: float | None) -> float | None:
    """asr_confidence của câu: trung bình xác suất các từ (Whisper, theo từ); không có từ thì
    exp(avg_logprob) của khối (docs/adr/0702)."""
    probs = [w.score for w in words if w.score is not None and math.isfinite(w.score)]
    if probs:
        return max(0.0, min(1.0, sum(probs) / len(probs)))
    if avg_logprob is not None and math.isfinite(avg_logprob):
        return max(0.0, min(1.0, math.exp(avg_logprob)))
    return None


def is_hallucination(no_speech_prob: float | None, avg_logprob: float | None) -> bool:
    """Câu Whisper tự nghĩ ra trên đoạn không có lời (quy tắc no_speech của Whisper)."""
    if no_speech_prob is None or avg_logprob is None:
        return False
    return no_speech_prob > NO_SPEECH_THRESHOLD and avg_logprob < LOG_PROB_THRESHOLD


def uncovered_spans(speech: list[tuple[float, float]], covered: list[tuple[float, float]],
                    min_len: float = RECOVER_MIN_S, pad: float = RECOVER_COVER_PAD_S,
                    merge_gap: float = RECOVER_MERGE_GAP_S) -> list[tuple[float, float]]:
    """Phần của các vùng có tiếng `speech` không nằm trong câu nào của `covered` (mỗi câu nới `pad` giây mỗi
    bên); hai phần cách nhau không quá `merge_gap` giây thì nối lại; bỏ phần ngắn hơn `min_len` giây."""
    cov = sorted((max(0.0, s - pad), e + pad) for s, e in covered if e > s)
    holes: list[tuple[float, float]] = []
    for s, e in sorted(speech):
        cur = s
        for cs, ce in cov:
            if ce <= cur or cs >= e:
                continue
            if cs > cur:
                holes.append((cur, cs))
            cur = max(cur, ce)
            if cur >= e:
                break
        if cur < e:
            holes.append((cur, e))
    merged: list[tuple[float, float]] = []
    for s, e in holes:
        if merged and s - merged[-1][1] <= merge_gap:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
    return [(s, e) for s, e in merged if e - s >= min_len]


def parse_cpu_list(text: str) -> set[int]:
    """Danh sách CPU dạng sysfs ("0-3,8,10-11") -> tập số hiệu CPU."""
    out: set[int] = set()
    for part in text.strip().split(","):
        part = part.strip()
        if not part:
            continue
        lo, sep, hi = part.partition("-")
        first = int(lo)
        last = int(hi) if sep else first
        out.update(range(first, last + 1))
    return out


def pin_to_performance_cores(cpulist: Path = PCORE_CPULIST) -> set[int] | None:
    """Trên CPU lai, giới hạn mọi luồng của tiến trình vào các P-core đang được phép dùng (docs/adr/0707).

    Trả tập CPU sau khi ghim; None khi không phải CPU lai, không đọc được, không còn P-core nào trong tập được
    phép (cpuset của container) hoặc tiến trình vốn đã chỉ chạy trên P-core. Luồng tạo sau (CTranslate2,
    onnxruntime, OpenMP của torch) kế thừa tập CPU của luồng tạo ra nó."""
    if not hasattr(os, "sched_setaffinity") or not cpulist.is_file():
        return None
    try:
        pcores = parse_cpu_list(cpulist.read_text())
        allowed = os.sched_getaffinity(0)
    except (OSError, ValueError):
        return None
    keep = allowed & pcores
    if not keep or keep == allowed:
        return None
    try:
        tids = [int(t) for t in os.listdir("/proc/self/task")]
    except OSError:
        tids = [0]
    for tid in tids:
        try:
            os.sched_setaffinity(tid, keep)
        except OSError:      # luồng vừa kết thúc
            pass
    return keep


@register(Stage.ASR, "faster_whisper", venv="speech")
class FasterWhisperASR(AdapterBase):
    """Whisper (large-v3 ở gpu12/gpu24, small ở cpu_debug) qua faster-whisper, suy luận theo lô có VAD."""

    def __init__(self, model: str = "/data/models/faster-whisper-large-v3",
                 compute_type: str = "int8_float16", batch_size: int = 8, beam_size: int = 5,
                 vad_filter: bool = True, device: str = "cuda", word_timestamps: bool = True,
                 cpu_threads: int | None = None) -> None:
        problems: list[str] = []
        if not isinstance(model, str) or not model:
            problems.append(f"model phải là đường dẫn thư mục model, nhận {model!r}")
        if compute_type not in COMPUTE_TYPES:
            problems.append(f"compute_type {compute_type!r} không hợp lệ ({sorted(COMPUTE_TYPES)})")
        for name, value, hi in (("batch_size", batch_size, 64), ("beam_size", beam_size, 20)):
            if not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= hi:
                problems.append(f"{name} phải là số nguyên 1..{hi}, nhận {value!r}")
        if not isinstance(vad_filter, bool) or not isinstance(word_timestamps, bool):
            problems.append("vad_filter, word_timestamps phải là true/false")
        if not isinstance(device, str) or not (device == "cpu" or device.startswith("cuda")):
            problems.append(f"device phải là cpu hoặc cuda[:n], nhận {device!r}")
        if cpu_threads is not None and (not isinstance(cpu_threads, int) or isinstance(cpu_threads, bool)
                                        or cpu_threads < 1):
            problems.append(f"cpu_threads phải là số nguyên >= 1 hoặc bỏ trống, nhận {cpu_threads!r}")
        if problems:
            raise AdapterError("INVALID_ADAPTER_PARAMS", "faster_whisper: " + "; ".join(problems))
        self.model = model
        self.compute_type = compute_type
        self.batch_size = batch_size
        self.beam_size = beam_size
        self.vad_filter = vad_filter
        self.device = device
        self.word_timestamps = word_timestamps
        self.cpu_threads = cpu_threads            # luồng CTranslate2 khi chạy CPU (docs/adr/0705)
        gpu = device.startswith("cuda")
        small = "small" in Path(model).name
        self.capabilities = Capabilities(
            languages=LANGUAGES,
            sample_rate=None,
            # README đo large-v2 int8 batch 8 khoảng 4,5 GB, fp16 batch 8 khoảng 6,1 GB; large-v3 chưa đo.
            vram_gb=(1.5 if small else 4.5 if compute_type.startswith("int8") else 6.1) if gpu else 0.0,
            needs_gpu=gpu,
            license="faster-whisper MIT; trọng số Whisper MIT",
            notes=("Nhận ngôn ngữ tự động (chỉ en, zh; ngôn ngữ khác dừng ở LANGUAGE_NOT_SUPPORTED); "
                   "VAD Silero; câu theo mốc thời gian của Whisper; asr_confidence là trung bình xác suất "
                   "các từ."),
        )
        self._model: Any = None
        self._pipeline: Any = None

    # ---- vòng đời ----

    def load(self) -> None:
        if self._model is None:
            self.wrap_load(self._load)  # lỗi nạp -> MODEL_LOAD_FAILED; OOM -> GPU_OUT_OF_MEMORY

    def _load(self) -> None:
        path = Path(self.model)
        missing = [f for f in MODEL_FILES if not (path / f).is_file()]
        if not path.is_dir() or missing:
            # Không để faster-whisper hiểu chuỗi là tên model rồi tải từ Hugging Face.
            raise AdapterError("MODEL_LOAD_FAILED",
                               f"faster_whisper: thư mục model {path} thiếu {missing or list(MODEL_FILES)} "
                               "(tải bằng scripts/fetch_models.py)")
        device, index = _split_device(self.device)
        if device == "cuda":
            # nạp cuBLAS/cuDNN 12.8 của wheel nvidia trước ctranslate2 (docs/dev/envs.md)
            import torch

            if not torch.cuda.is_available():
                raise AdapterError("MODEL_LOAD_FAILED",
                                   f"faster_whisper: device {self.device} nhưng máy không có CUDA")
        elif self.compute_type not in FLOAT_COMPUTE_TYPES:
            pinned = pin_to_performance_cores()
            if pinned is not None:
                log.info("faster_whisper: CPU lai, ghim tiến trình vào P-core %s để int8 cho kết quả tái lập "
                         "được (docs/adr/0707)", sorted(pinned))
        from faster_whisper import BatchedInferencePipeline, WhisperModel

        try:
            model = WhisperModel(str(path), device=device, device_index=index, compute_type=self.compute_type,
                                 cpu_threads=self.cpu_threads or 0)
        except Exception as e:
            if is_ct2_oom(e):
                raise AdapterError("GPU_OUT_OF_MEMORY", f"faster_whisper: hết VRAM khi nạp model: {e}") from e
            raise
        self._model = model
        self._pipeline = BatchedInferencePipeline(model=model)

    def unload(self) -> None:
        self._pipeline = None
        model, self._model = self._model, None
        if model is not None:
            try:
                model.model.unload_model()   # ctranslate2 trả VRAM ngay, không chờ gc
            except Exception:  # bản ctranslate2 cũ không có unload_model: gc vẫn dọn
                pass
            del model
        free_cuda()

    # ---- chép lời ----

    def transcribe(self, audio: Path, language: str | None, progress: ProgressFn) -> AsrResult:
        if self._pipeline is None:
            raise AdapterError("MODEL_NOT_LOADED", "gọi load() trước")
        if language is not None and language not in LANGUAGES:
            raise AdapterError("LANGUAGE_NOT_SUPPORTED",
                               f"faster_whisper chỉ chép lời en, zh; nhận {language}",
                               detected_lang=language, detected_lang_prob=None)
        audio = Path(audio)
        if not audio.is_file():
            raise AdapterError("FFMPEG_FAILED", f"faster_whisper: không có file audio {audio}")
        try:
            return self._transcribe(audio, language, progress)
        except AdapterError:
            raise
        except Exception as e:
            if is_ct2_oom(e):
                raise AdapterError("GPU_OUT_OF_MEMORY", f"faster_whisper: hết VRAM khi chép lời: {e}") from e
            raise

    def _transcribe(self, audio: Path, language: str | None, progress: ProgressFn) -> AsrResult:
        from faster_whisper.audio import decode_audio

        sr = int(self._model.feature_extractor.sampling_rate)
        samples = decode_audio(str(audio), sampling_rate=sr)
        duration = len(samples) / sr
        progress(0.02, "Đang nhận biết ngôn ngữ" if language is None else "Đang nhận dạng lời thoại")
        if self.vad_filter:
            seg_iter, info = self._pipeline.transcribe(
                samples, language=language, beam_size=self.beam_size, batch_size=self.batch_size,
                vad_filter=True, word_timestamps=self.word_timestamps, without_timestamps=False,
                language_detection_segments=LANG_DETECTION_SEGMENTS)
        else:
            # Tắt VAD: giải mã tuần tự cả file (chế độ theo lô không chia được audio dài khi không có VAD).
            # Không đặt câu trước làm ngữ cảnh, như chế độ theo lô, để tránh lặp câu trên phim dài.
            seg_iter, info = self._model.transcribe(
                samples, language=language, beam_size=self.beam_size, vad_filter=False,
                word_timestamps=self.word_timestamps, condition_on_previous_text=False,
                language_detection_segments=LANG_DETECTION_SEGMENTS)
        detected = str(info.language or "")
        prob = float(info.language_probability) if language is None else 1.0
        if language is None:
            log.info("faster_whisper: nhận ra ngôn ngữ %s (p=%.3f), %.1f/%.1f s có tiếng sau VAD", detected,
                     prob, float(info.duration_after_vad or 0.0), duration)
        supported = language is not None or detected in LANGUAGES
        segments: list[Segment] = []
        dropped = 0
        reached = 0.0                     # giây âm thanh đã chép (không lùi khi câu sau kết thúc sớm hơn)
        for raw in seg_iter:
            seg = self._to_segment(raw, len(segments) + 1, duration)
            if seg is None:
                dropped += 1
                continue
            segments.append(seg)
            reached = max(reached, seg.end)
            progress(0.05 + 0.95 * min(1.0, reached / duration if duration > 0 else 1.0),
                     f"Đã nhận dạng {int(reached)}/{int(round(duration))} giây âm thanh")
            if not supported:
                # Ngôn ngữ ngoài en/zh: một câu là đủ làm bằng chứng có lời nói; run_asr báo
                # LANGUAGE_NOT_SUPPORTED, không chép hết cả phim bằng ngôn ngữ không dùng được.
                break
        close = getattr(seg_iter, "close", None)
        if callable(close):
            close()
        if self.vad_filter and supported and duration > 0:
            found = self._recover(samples, sr, segments, language or detected)
            if found:
                log.info("faster_whisper: chép lại %d câu ở vùng có tiếng bị bỏ sót", len(found))
                merged = sorted(segments + found, key=lambda s: (s.start, s.end))
                segments = [replace(s, id=i) for i, s in enumerate(merged, start=1)]
        if dropped:
            log.info("faster_whisper: bỏ %d câu không có lời (no_speech_prob cao, avg_logprob thấp)", dropped)
        progress(1.0, f"Đã nhận dạng {int(round(duration))}/{int(round(duration))} giây âm thanh")
        return AsrResult(segments=segments, language=language or detected, language_prob=prob)

    def _recover(self, samples: Any, sr: int, segments: list[Segment], language: str) -> list[Segment]:
        """Chép lại tuần tự các vùng có tiếng mà chế độ theo lô bỏ sót (docs/adr/0706)."""
        from faster_whisper.vad import VadOptions, get_speech_timestamps

        # Cùng VadOptions mặc định của BatchedInferencePipeline.transcribe (chunk_length 30 s).
        chunk = float(getattr(self._model.feature_extractor, "chunk_length", 30) or 30)
        spans = get_speech_timestamps(samples, VadOptions(max_speech_duration_s=chunk,
                                                          min_silence_duration_ms=160), sampling_rate=sr)
        speech = [(float(t["start"]) / sr, float(t["end"]) / sr) for t in spans]
        duration = len(samples) / sr
        found: list[Segment] = []
        for lo, hi in uncovered_spans(speech, [(s.start, s.end) for s in segments]):
            a = max(0.0, lo - RECOVER_SLICE_PAD_S)
            b = min(duration, hi + RECOVER_SLICE_PAD_S)
            piece = samples[int(a * sr):int(b * sr)]
            seg_iter, _info = self._model.transcribe(
                piece, language=language, beam_size=self.beam_size, vad_filter=False,
                word_timestamps=self.word_timestamps, condition_on_previous_text=False,
                temperature=0.0)   # như chế độ theo lô: không lấy mẫu ngẫu nhiên, chạy lại ra cùng kết quả
            for raw in seg_iter:
                seg = self._to_segment(raw, 0, b - a)
                if seg is None:
                    continue
                seg = _shift(seg, a)
                if seg.words:
                    # Giải mã tuần tự trên lát cắt hay mở câu bằng mốc <|0.00|> (đầu lát, trước lời nói):
                    # thu mốc câu về từ đầu và từ cuối theo mốc từ của Whisper.
                    ws = min(w.start for w in seg.words)
                    we = max(w.end for w in seg.words)
                    if we > ws:
                        seg = replace(seg, start=max(seg.start, ws), end=min(seg.end, we))
                mid = (seg.start + seg.end) / 2
                if lo - RECOVER_SLICE_PAD_S <= mid <= hi + RECOVER_SLICE_PAD_S:   # không chép trùng câu kề
                    found.append(seg)
        return found

    def _to_segment(self, raw: Any, idx: int, duration: float) -> Segment | None:
        text = str(raw.text or "").strip()
        if not text or is_hallucination(_num(raw.no_speech_prob), _num(raw.avg_logprob)):
            return None
        if not any(ch.isalnum() for ch in text):   # chỉ ký hiệu (♪, ...) hoặc dấu câu
            return None
        start = max(0.0, float(raw.start))
        end = min(float(raw.end), duration) if duration > 0 else float(raw.end)
        if end <= start:
            return None
        words: list[Word] = []
        for w in raw.words or []:
            wt = str(w.word or "").strip()
            if not wt:
                continue
            ws = min(max(float(w.start), start), end)
            we = min(max(float(w.end), ws), end)
            words.append(Word(text=wt, start=ws, end=we, score=_num(w.probability)))
        return Segment(id=idx, start=start, end=end, text=text, words=words,
                       asr_confidence=segment_confidence(words, _num(raw.avg_logprob)))


def _shift(seg: Segment, offset: float) -> Segment:
    """Dời mốc câu và từ (chép trên lát cắt bắt đầu ở `offset` giây) về mốc của cả file."""
    words = [replace(w, start=w.start + offset, end=w.end + offset) for w in seg.words or []]
    return replace(seg, start=seg.start + offset, end=seg.end + offset, words=words)


def _num(x: Any) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _split_device(device: str) -> tuple[str, int]:
    """"cuda:1" -> ("cuda", 1); "cpu" -> ("cpu", 0)."""
    if ":" in device:
        name, _, idx = device.partition(":")
        try:
            return name, int(idx)
        except ValueError:
            raise AdapterError("INVALID_ADAPTER_PARAMS",
                               f"faster_whisper: device {device!r} sai dạng") from None
    return device, 0


__all__ = ["FasterWhisperASR", "is_ct2_oom", "is_hallucination", "parse_cpu_list", "pin_to_performance_cores",
           "segment_confidence", "uncovered_spans"]
