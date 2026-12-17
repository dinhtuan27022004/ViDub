"""Adapter diarize.pyannote: nhận ra ai đang nói bằng pyannote.audio 4 với pipeline
speaker-diarization-community-1 đọc từ thư mục cục bộ. Chạy trong venv "speech".

API đọc ngày 11/10/2026 trong wheel pyannote.audio 4.0.7 của venv speech:
  Pipeline.from_pretrained(<thư mục có config.yaml>) đọc $model/segmentation, $model/embedding,
      $model/plda trong cùng thư mục, không gọi mạng. Chuỗi KHÔNG phải đường dẫn có sẵn bị hiểu là repo
      Hugging Face và tải về (cần token), nên adapter tự kiểm thư mục trước.
  SpeakerDiarization.apply(file, num_speakers=None, min_speakers=None, max_speakers=None, hook=None)
      -> DiarizeOutput(speaker_diarization, exclusive_speaker_diarization, speaker_embeddings).
      file nhận {"waveform": Tensor[C, T], "sample_rate": sr} (không cần torchcodec giải mã).
      hook(step_name, artifact, file=..., total=None, completed=None): các bước "segmentation",
      "speaker_counting", "embeddings" (có total/completed), "discrete_diarization".
      exclusive_speaker_diarization: mỗi thời điểm chỉ một người nói, ghép thẳng với mốc câu của ASR.
  Pipeline.to(torch.device) đưa model lên GPU (mặc định chạy CPU). Kết quả nhãn SPEAKER_00, SPEAKER_01...
  pyannote.audio.telemetry gửi số liệu sử dụng khi PYANNOTE_METRICS_ENABLED bật: adapter đặt mặc định tắt
  (dữ liệu người dùng, chạy offline).
Model gated: chỉ scripts/fetch_models.py cần HF_TOKEN để tải trước; lúc chạy khâu không cần token
(mục "Cô lập môi trường": HF_TOKEN không truyền cho tiến trình khâu; docs/adr/0704).
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

from dubcore.core.interfaces import (
    AdapterBase,
    AdapterError,
    Capabilities,
    ProgressFn,
    SpeakerTurn,
    Stage,
    free_cuda,
)
from dubcore.core.registry import register

log = logging.getLogger(__name__)

PIPELINE_FILES = ("config.yaml",)
# Tỉ lệ tiến độ của từng bước pipeline (đo trên clip 30 s: nhúng giọng chiếm phần lớn thời gian).
_STEP_SPAN = {"segmentation": (0.0, 0.25), "speaker_counting": (0.25, 0.3), "embeddings": (0.3, 0.9),
              "discrete_diarization": (0.9, 0.97)}
_STEP_MSG = {"segmentation": "Đang tìm đoạn có người nói", "speaker_counting": "Đang đếm số người nói",
             "embeddings": "Đang so sánh giọng các đoạn", "discrete_diarization": "Đang gán người nói"}


def merge_turns(turns: list[SpeakerTurn], gap: float = 0.0) -> list[SpeakerTurn]:
    """Sắp theo start và nối các lượt liền nhau của cùng một người (cách nhau không quá gap giây)."""
    out: list[SpeakerTurn] = []
    for t in sorted(turns, key=lambda t: (t.start, t.end)):
        if out and out[-1].label == t.label and t.start - out[-1].end <= gap:
            out[-1] = SpeakerTurn(start=out[-1].start, end=max(out[-1].end, t.end), label=t.label)
        else:
            out.append(SpeakerTurn(start=t.start, end=t.end, label=t.label))
    return out


def make_exclusive(turns: list[SpeakerTurn]) -> list[SpeakerTurn]:
    """Bỏ chồng lời: đoạn chồng nhau thuộc lượt bắt đầu sau (người chen vào), lượt trước bị cắt ngắn
    (lượt nằm trọn trong lượt khác thì lượt ngoài bị tách đôi)."""
    out: list[SpeakerTurn] = []
    for t in sorted(turns, key=lambda t: (t.start, t.end)):
        nxt: list[SpeakerTurn] = []
        for o in out:
            if o.end <= t.start or o.start >= t.end:
                nxt.append(o)
                continue
            if o.start < t.start:
                nxt.append(SpeakerTurn(start=o.start, end=t.start, label=o.label))
            if o.end > t.end:
                nxt.append(SpeakerTurn(start=t.end, end=o.end, label=o.label))
        nxt.append(t)
        out = sorted(nxt, key=lambda t: (t.start, t.end))
    return [t for t in out if t.end > t.start]


@register(Stage.DIARIZE, "pyannote", venv="speech")
class PyannoteDiarizer(AdapterBase):
    """pyannote/speaker-diarization-community-1 (dự phòng: speaker-diarization-3.1 cùng giao diện)."""

    def __init__(self, model: str = "/data/models/speaker-diarization-community-1", device: str = "cuda",
                 exclusive: bool = True, ref_min_s: float = 4.0, ref_max_s: float = 10.0,
                 ref_min_confidence: float = 0.7, cpu_threads: int | None = None) -> None:
        problems: list[str] = []
        if not isinstance(model, str) or not model:
            problems.append(f"model phải là đường dẫn thư mục pipeline, nhận {model!r}")
        if not isinstance(device, str) or not (device == "cpu" or device.startswith("cuda")):
            problems.append(f"device phải là cpu hoặc cuda[:n], nhận {device!r}")
        if not isinstance(exclusive, bool):
            problems.append(f"exclusive phải là true/false, nhận {exclusive!r}")
        if not (isinstance(ref_min_s, (int, float)) and isinstance(ref_max_s, (int, float))
                and 0 < ref_min_s <= ref_max_s):
            problems.append(f"cần 0 < ref_min_s <= ref_max_s, nhận {ref_min_s!r}, {ref_max_s!r}")
        if not isinstance(ref_min_confidence, (int, float)) or not 0.0 <= ref_min_confidence <= 1.0:
            problems.append(f"ref_min_confidence phải trong [0; 1], nhận {ref_min_confidence!r}")
        if cpu_threads is not None and (not isinstance(cpu_threads, int) or isinstance(cpu_threads, bool)
                                        or cpu_threads < 1):
            problems.append(f"cpu_threads phải là số nguyên >= 1 hoặc bỏ trống, nhận {cpu_threads!r}")
        if problems:
            raise AdapterError("INVALID_ADAPTER_PARAMS", "pyannote: " + "; ".join(problems))
        self.model = model
        self.device = device
        self.exclusive = exclusive
        self.cpu_threads = cpu_threads            # chỉ có tác dụng khi chạy CPU (docs/adr/0705)
        # Ba tham số mẫu giọng do khâu diarize đọc từ params (dubcore.audio.refs.extract_ref_samples).
        self.ref_min_s = float(ref_min_s)
        self.ref_max_s = float(ref_max_s)
        self.ref_min_confidence = float(ref_min_confidence)
        gpu = device.startswith("cuda")
        self.capabilities = Capabilities(
            languages=frozenset({"en", "zh"}),     # không phụ thuộc ngôn ngữ; khai báo theo hệ thống
            sample_rate=None,
            vram_gb=1.5 if gpu else 0.0,           # ước tính (segmentation + WeSpeaker ResNet34), chưa đo
            needs_gpu=gpu,
            license="pyannote.audio MIT; speaker-diarization-community-1 CC-BY-4.0 (gated, ghi nguồn)",
            notes=("Chế độ exclusive: mỗi thời điểm một người nói. min/max số người nói từ options.diarize. "
                   "Chạy offline từ thư mục model, không cần HF_TOKEN lúc chạy."),
        )
        self._pipeline: Any = None

    # ---- vòng đời ----

    def load(self) -> None:
        if self._pipeline is None:
            self.wrap_load(self._load)  # lỗi nạp -> MODEL_LOAD_FAILED; OOM để dubcore.run đổi mã 10

    def _load(self) -> None:
        path = Path(self.model)
        missing = [f for f in PIPELINE_FILES if not (path / f).is_file()]
        if not path.is_dir() or missing:
            raise AdapterError("MODEL_LOAD_FAILED",
                               f"pyannote: thư mục pipeline {path} thiếu {missing or list(PIPELINE_FILES)} "
                               "(model gated: tải trước bằng scripts/fetch_models.py với HF_TOKEN)")
        os.environ.setdefault("PYANNOTE_METRICS_ENABLED", "false")
        os.environ.setdefault("HF_HUB_OFFLINE", "1")
        import torch
        from pyannote.audio import Pipeline

        if self.device.startswith("cuda") and not torch.cuda.is_available():
            raise AdapterError("MODEL_LOAD_FAILED", f"pyannote: device {self.device} nhưng máy không có CUDA")
        if self.device == "cpu" and self.cpu_threads:
            torch.set_num_threads(self.cpu_threads)   # mỗi khâu một tiến trình: không ảnh hưởng khâu khác
        pipeline = Pipeline.from_pretrained(str(path))
        if pipeline is None:
            raise AdapterError("MODEL_LOAD_FAILED", f"pyannote: không dựng được pipeline từ {path}")
        pipeline.to(torch.device(self.device))
        self._pipeline = pipeline

    def unload(self) -> None:
        self._pipeline = None
        free_cuda()

    # ---- tách người nói ----

    def diarize(self, audio: Path, min_speakers: int | None, max_speakers: int | None,
                progress: ProgressFn) -> list[SpeakerTurn]:
        if self._pipeline is None:
            raise AdapterError("MODEL_NOT_LOADED", "gọi load() trước")
        audio = Path(audio)
        if not audio.is_file():
            raise AdapterError("FFMPEG_FAILED", f"pyannote: không có file audio {audio}")
        lo, hi = _bounds(min_speakers, max_speakers)
        waveform, sr = self._read(audio)
        duration = waveform.shape[-1] / sr
        if duration <= 0:
            return []

        def hook(step: str, _artifact: Any, file: Any = None, total: int | None = None,
                 completed: int | None = None) -> None:
            span = _STEP_SPAN.get(step)
            if span is None:
                return
            frac = 1.0
            if total:
                frac = min(1.0, max(0.0, float(completed or 0) / float(total)))
            progress(span[0] + (span[1] - span[0]) * frac, _STEP_MSG[step])

        progress(0.0, "Đang tìm đoạn có người nói")
        import torch

        with torch.inference_mode():
            output = self._pipeline({"waveform": waveform, "sample_rate": sr}, min_speakers=lo,
                                    max_speakers=hi, hook=hook)
        annotation, is_exclusive = self._annotation(output)
        turns = [SpeakerTurn(start=max(0.0, float(seg.start)), end=min(float(seg.end), duration),
                             label=str(lab)) for seg, _track, lab in annotation.itertracks(yield_label=True)]
        turns = [t for t in turns if t.end > t.start]
        if self.exclusive:
            # pipeline 3.1 (legacy) không có kết quả exclusive: tự bỏ phần chồng lời
            turns = merge_turns(turns if is_exclusive else make_exclusive(turns))
        else:
            turns.sort(key=lambda t: (t.start, t.end, t.label))
        n = len({t.label for t in turns})
        progress(1.0, f"Đã nhận ra {n} người nói")
        log.info("pyannote: %d người nói, %d lượt (%s, exclusive=%s, min=%s, max=%s)", n, len(turns),
                 self.device, self.exclusive, lo, hi)
        return turns

    def _annotation(self, output: Any) -> tuple[Any, bool]:
        """DiarizeOutput (pyannote 4) hoặc Annotation (pipeline legacy 3.1); kèm cờ "đã exclusive"."""
        if hasattr(output, "speaker_diarization"):
            if self.exclusive and getattr(output, "exclusive_speaker_diarization", None) is not None:
                return output.exclusive_speaker_diarization, True
            return output.speaker_diarization, False
        return output, False

    @staticmethod
    def _read(path: Path) -> tuple[Any, int]:
        """WAV -> Tensor [1, T] float32 (mono, giữ tần số gốc; pipeline tự đổi về 16 kHz)."""
        import numpy as np
        import soundfile as sf
        import torch

        wav, sr = sf.read(str(path), dtype="float32", always_2d=True)
        mono = np.ascontiguousarray(wav.mean(axis=1, dtype=np.float32))
        return torch.from_numpy(mono)[None, :], int(sr)


def _bounds(min_speakers: int | None, max_speakers: int | None) -> tuple[int | None, int | None]:
    """Kẹp số người nói: bỏ giá trị < 1; min > max thì hạ min về max."""
    lo = int(min_speakers) if min_speakers is not None and int(min_speakers) >= 1 else None
    hi = int(max_speakers) if max_speakers is not None and int(max_speakers) >= 1 else None
    if lo is not None and hi is not None and lo > hi:
        lo = hi
    return lo, hi


__all__ = ["PyannoteDiarizer", "make_exclusive", "merge_turns"]
