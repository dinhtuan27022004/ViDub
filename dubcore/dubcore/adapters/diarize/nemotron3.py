"""Adapter diarize.nemotron3: nhận ra ai đang nói bằng nvidia/Nemotron-3-Diarization (Sortformer 8 kênh) của
NeMo, đọc file .nemo cục bộ. Chạy trong venv "nemo" (Python 3.12, NeMo nhánh main ghim commit; docs/adr/1002).

API đọc ngày 16/10/2026 trong nemo-toolkit 3.1.0+218d0b4 của venv nemo:
  SortformerEncLabelModel.restore_from(restore_path=<file .nemo>, map_location=device, strict=False) nạp model
      không gọi mạng (from_pretrained với tên repo thì tải về, cần token: adapter không bao giờ gọi).
  model.sortformer_modules.{chunk_len, chunk_right_context, fifo_len, spkcache_update_period, spkcache_len}:
      preset offline của model card (độ trễ 30,4 s, khung 80 ms); model._check_streaming_parameters() kiểm.
  model.diarize(audio=np.ndarray float32 16 kHz mono, sample_rate=16000, batch_size=1,
      include_tensor_outputs=True, num_workers=0, verbose=False)
      -> ([[ "begin end speaker_<k>", ... ]], [Tensor[1, frames, 8]]): lượt nói và xác suất từng kênh.
  Kênh người nói theo thứ tự xuất hiện, tối đa sortformer_modules.n_spk = 8 mỗi file: phim nhiều nhân vật hơn
  thì người thứ 9 trở đi bị gán nhầm vào kênh khác. Adapter ghi cảnh báo khi cả 8 kênh đều hoạt động.
  Model không nhận số người nói: min_speakers bị bỏ qua; max_speakers = k thì adapter giữ k kênh nói nhiều
  nhất và chuyển mỗi lượt của kênh khác sang kênh có xác suất trung bình cao nhất trong k kênh đó
  (limit_speakers).
Số đo trên bench diar_v0 (ADR 1001): đầu vào tiếng gốc (mix) tốt hơn stems/vocals.wav, nên preset dùng
input: mix.
File dài hơn window_s + overlap_s (docs/adr/1003): chạy từng cửa sổ window_s giây chồng nhau overlap_s; cửa
sổ nào vẫn dùng hết 8 kênh thì chia đôi (không dưới min_window_s). Nhãn cục bộ được nối thành nhân vật của cả
file bằng dubcore.audio.speaker_link: ghép theo thời gian cùng nói trong vùng chồng, rồi gom cụm theo cosine
embedding TitaNet-L (nvidia/speakerverification_en_titanet_large, CC-BY-4.0) >= link_threshold.
  EncDecSpeakerLabelModel.restore_from(<file .nemo>); infer_segment(np.ndarray 16 kHz)
      -> (emb [1, 192], logits).
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

from dubcore.adapters.diarize.pyannote import make_exclusive, merge_turns
from dubcore.audio.speaker_link import (
    Node,
    embedding_spans,
    limit_clusters,
    link_speakers,
    overlap_links,
    plan_windows,
    stitch,
)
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

MODEL_FILE = "Nemotron-3-Diarization.nemo"
EMBED_FILE = "speakerverification_en_titanet_large.nemo"
SAMPLE_RATE = 16_000
ACTIVE_PROB = 0.5               # kênh có xác suất đỉnh trên mức này coi là có người nói
# Preset offline của model card (khung 80 ms): chunk 340, ngữ cảnh phải 40, FIFO 40, cập nhật cache 300.
OFFLINE = {"chunk_len": 340, "chunk_right_context": 40, "fifo_len": 40, "spkcache_update_period": 300,
           "spkcache_len": 264}


@register(Stage.DIARIZE, "nemotron3", venv="nemo")
class Nemotron3Diarizer(AdapterBase):
    """nvidia/Nemotron-3-Diarization qua NeMo, chế độ offline, mỗi file tối đa 8 người nói."""

    def __init__(self, model: str = "/data/models/nemotron-3-diarization", device: str = "cuda",
                 exclusive: bool = True, chunk_len: int = OFFLINE["chunk_len"],
                 chunk_right_context: int = OFFLINE["chunk_right_context"],
                 fifo_len: int = OFFLINE["fifo_len"],
                 spkcache_update_period: int = OFFLINE["spkcache_update_period"],
                 spkcache_len: int = OFFLINE["spkcache_len"], window_s: float = 300.0,
                 overlap_s: float = 30.0, min_window_s: float = 60.0, link_threshold: float = 0.5,
                 embedding_model: str = "/data/models/titanet-large", ref_min_s: float = 4.0,
                 ref_max_s: float = 10.0, ref_min_confidence: float = 0.7,
                 cpu_threads: int | None = None) -> None:
        problems: list[str] = []
        if not isinstance(model, str) or not model:
            problems.append(f"model phải là thư mục chứa {MODEL_FILE} hoặc chính file .nemo, nhận {model!r}")
        if not isinstance(device, str) or not (device == "cpu" or device.startswith("cuda")):
            problems.append(f"device phải là cpu hoặc cuda[:n], nhận {device!r}")
        if not isinstance(exclusive, bool):
            problems.append(f"exclusive phải là true/false, nhận {exclusive!r}")
        stream = {"chunk_len": chunk_len, "chunk_right_context": chunk_right_context, "fifo_len": fifo_len,
                  "spkcache_update_period": spkcache_update_period, "spkcache_len": spkcache_len}
        for name, v in stream.items():
            if not isinstance(v, int) or isinstance(v, bool) or v < (1 if name == "chunk_len" else 0):
                lo = ">= 1" if name == "chunk_len" else ">= 0"
                problems.append(f"{name} phải là số nguyên {lo}, nhận {v!r}")
        num = (int, float)
        if not (isinstance(window_s, num) and isinstance(overlap_s, num) and isinstance(min_window_s, num)
                and 0 <= overlap_s < min_window_s <= window_s) or isinstance(window_s, bool):
            problems.append("cần 0 <= overlap_s < min_window_s <= window_s, nhận "
                            f"{overlap_s!r}, {min_window_s!r}, {window_s!r}")
        if (not isinstance(link_threshold, num) or isinstance(link_threshold, bool)
                or not -1 <= link_threshold <= 1):
            problems.append(f"link_threshold phải trong [-1; 1], nhận {link_threshold!r}")
        if not isinstance(embedding_model, str) or not embedding_model:
            problems.append(f"embedding_model phải là thư mục chứa {EMBED_FILE}, nhận {embedding_model!r}")
        if not (isinstance(ref_min_s, (int, float)) and isinstance(ref_max_s, (int, float))
                and 0 < ref_min_s <= ref_max_s):
            problems.append(f"cần 0 < ref_min_s <= ref_max_s, nhận {ref_min_s!r}, {ref_max_s!r}")
        if not isinstance(ref_min_confidence, (int, float)) or not 0.0 <= ref_min_confidence <= 1.0:
            problems.append(f"ref_min_confidence phải trong [0; 1], nhận {ref_min_confidence!r}")
        if cpu_threads is not None and (not isinstance(cpu_threads, int) or isinstance(cpu_threads, bool)
                                        or cpu_threads < 1):
            problems.append(f"cpu_threads phải là số nguyên >= 1 hoặc bỏ trống, nhận {cpu_threads!r}")
        if problems:
            raise AdapterError("INVALID_ADAPTER_PARAMS", "nemotron3: " + "; ".join(problems))
        self.model = model
        self.device = device
        self.exclusive = exclusive
        self.stream = stream
        self.window_s, self.overlap_s = float(window_s), float(overlap_s)
        self.min_window_s = float(min_window_s)
        self.link_threshold = float(link_threshold)
        self.embedding_model = embedding_model
        self.cpu_threads = cpu_threads            # chỉ có tác dụng khi chạy CPU (docs/adr/0705)
        # Ba tham số mẫu giọng do khâu diarize đọc từ params (dubcore.audio.refs.extract_ref_samples).
        self.ref_min_s = float(ref_min_s)
        self.ref_max_s = float(ref_max_s)
        self.ref_min_confidence = float(ref_min_confidence)
        gpu = device.startswith("cuda")
        self.capabilities = Capabilities(
            languages=frozenset({"en", "zh"}),     # train có AISHELL-4, AliMeeting; khai báo theo hệ thống
            sample_rate=None,
            vram_gb=1.0 if gpu else 0.0,           # đo trên bench diar_v0: đỉnh 0,58 GB với clip 4 phút
            needs_gpu=gpu,
            license="nvidia/Nemotron-3-Diarization OpenMDW-1.1 (dùng thương mại được); NeMo Apache-2.0",
            notes=("Tối đa 8 người nói mỗi cửa sổ; file dài chạy theo cửa sổ và nối nhãn bằng embedding "
                   "TitaNet-L. Bỏ qua min_speakers. Chế độ exclusive: mỗi thời điểm một người nói. Chạy "
                   "offline từ file .nemo, không cần HF_TOKEN."),
        )
        self._model: Any = None
        self._embedder: Any = None
        self.n_channels = 8

    # ---- vòng đời ----

    def load(self) -> None:
        if self._model is None:
            self.wrap_load(self._load)  # lỗi nạp -> MODEL_LOAD_FAILED; OOM để dubcore.run đổi mã 10

    def _model_file(self) -> Path:
        path = Path(self.model)
        f = path / MODEL_FILE if path.is_dir() else path
        if not f.is_file() or f.suffix != ".nemo":
            raise AdapterError("MODEL_LOAD_FAILED",
                               f"nemotron3: không có {path / MODEL_FILE if path.is_dir() else path} "
                               "(model gated: tải trước bằng scripts/fetch_models.py "
                               "--only nemotron-3-diarization với HF_TOKEN)")
        return f

    def _load(self) -> None:
        f = self._model_file()
        os.environ.setdefault("HF_HUB_OFFLINE", "1")
        import torch
        from nemo.collections.asr.models import SortformerEncLabelModel

        if self.device.startswith("cuda") and not torch.cuda.is_available():
            raise AdapterError("MODEL_LOAD_FAILED",
                               f"nemotron3: device {self.device} nhưng máy không có CUDA")
        if self.device == "cpu" and self.cpu_threads:
            torch.set_num_threads(self.cpu_threads)   # mỗi khâu một tiến trình: không ảnh hưởng khâu khác
        model = SortformerEncLabelModel.restore_from(restore_path=str(f), map_location=self.device,
                                                     strict=False)
        model.eval()
        modules = model.sortformer_modules
        for k, v in self.stream.items():
            setattr(modules, k, v)
        try:
            model._check_streaming_parameters()
        except ValueError as e:
            raise AdapterError("INVALID_ADAPTER_PARAMS",
                               f"nemotron3: tham số streaming không hợp lệ: {e}") from e
        self.n_channels = int(getattr(modules, "n_spk", 8))
        self._model = model

    def _load_embedder(self) -> Any:
        """TitaNet-L chỉ nạp khi file cần nhiều cửa sổ (file ngắn không tốn thêm thời gian, VRAM)."""
        if self._embedder is None:
            path = Path(self.embedding_model)
            f = path / EMBED_FILE if path.is_dir() else path
            if not f.is_file():
                raise AdapterError("MODEL_LOAD_FAILED",
                                   f"nemotron3: không có {f} (scripts/fetch_models.py --only titanet-large)")
            from nemo.collections.asr.models import EncDecSpeakerLabelModel

            try:
                emb = EncDecSpeakerLabelModel.restore_from(restore_path=str(f), map_location=self.device)
            except Exception as e:  # noqa: BLE001 - checkpoint hỏng hay sai định dạng
                raise AdapterError("MODEL_LOAD_FAILED", f"nemotron3: không nạp được {f}: {e}") from e
            emb.eval()
            self._embedder = emb
        return self._embedder

    def unload(self) -> None:
        self._model = None
        self._embedder = None
        free_cuda()

    # ---- tách người nói ----

    def diarize(self, audio: Path, min_speakers: int | None, max_speakers: int | None,
                progress: ProgressFn) -> list[SpeakerTurn]:
        if self._model is None:
            raise AdapterError("MODEL_NOT_LOADED", "gọi load() trước")
        audio = Path(audio)
        if not audio.is_file():
            raise AdapterError("FFMPEG_FAILED", f"nemotron3: không có file audio {audio}")
        if min_speakers is not None:
            log.info("nemotron3: bỏ qua min_speakers=%s (model tự đếm, tối đa %d)", min_speakers,
                     self.n_channels)
        wav = self._read(audio)
        duration = len(wav) / SAMPLE_RATE
        if duration <= 0:
            return []
        progress(0.0, "Đang tìm đoạn có người nói")
        windows = self._run_windows(wav, plan_windows(duration, self.window_s, self.overlap_s), progress)
        if len(windows) == 1:
            (_, _), turns, prob, active = windows[0]
            if active >= self.n_channels:
                log.warning("nemotron3: cả %d kênh người nói đều hoạt động trong %s: phim có thể nhiều nhân "
                            "vật hơn mức model tách được, người thứ %d trở đi bị gán vào kênh khác",
                            self.n_channels, audio.name, self.n_channels + 1)
            if max_speakers is not None and int(max_speakers) >= 1:
                turns = limit_speakers(turns, prob, int(max_speakers), duration)
        else:
            progress(0.85, "Đang nối người nói giữa các đoạn")
            turns = self._link(wav, windows, max_speakers)
        if self.exclusive:
            turns = merge_turns(make_exclusive(turns))
        else:
            turns.sort(key=lambda t: (t.start, t.end, t.label))
        n = len({t.label for t in turns})
        progress(1.0, f"Đã nhận ra {n} người nói")
        log.info("nemotron3: %d người nói, %d lượt, %d cửa sổ (%s, exclusive=%s)", n, len(turns),
                 len(windows), self.device, self.exclusive)
        return turns

    def _diarize_window(self, wav: Any, a: float, b: float) -> tuple[list[SpeakerTurn], Any, int]:
        """Nemotron trên wav[a:b]: lượt nói (mốc tuyệt đối, nhãn speaker_<k> cục bộ), xác suất, số kênh
        dùng."""
        import torch

        seg = wav[int(round(a * SAMPLE_RATE)):int(round(b * SAMPLE_RATE))]
        if len(seg) == 0:
            return [], [[0.0] * self.n_channels], 0
        with torch.inference_mode():
            segments, probs = self._model.diarize(audio=seg, sample_rate=SAMPLE_RATE, batch_size=1,
                                                  include_tensor_outputs=True, num_workers=0, verbose=False)
        dur = len(seg) / SAMPLE_RATE
        turns = []
        for s in segments[0]:
            t = parse_segment(s, dur)
            if t is not None:
                turns.append(SpeakerTurn(start=t.start + a, end=t.end + a, label=t.label))
        return turns, probs[0], active_channels(probs[0])

    def _run_windows(self, wav: Any, plan: list[tuple[float, float]], progress: ProgressFn
                     ) -> list[tuple[tuple[float, float], list[SpeakerTurn], Any, int]]:
        """Chạy từng cửa sổ; cửa sổ dùng hết kênh mà còn chia được (>= 2 x min_window_s) thì chia đôi, hai nửa
        chồng nhau overlap_s. Kết quả theo thứ tự thời gian."""
        done: list[tuple[tuple[float, float], list[SpeakerTurn], Any, int]] = []
        todo = list(plan)
        total = plan[-1][1] if plan else 0.0
        while todo:
            a, b = todo.pop(0)
            turns, prob, active = self._diarize_window(wav, a, b)
            if active >= self.n_channels and b - a >= 2 * self.min_window_s:
                mid = (a + b) / 2
                log.info("nemotron3: cửa sổ %.0f-%.0f s dùng hết %d kênh, chia đôi", a, b, self.n_channels)
                todo[:0] = [(a, mid + self.overlap_s / 2), (mid - self.overlap_s / 2, b)]
                continue
            if active >= self.n_channels:
                log.warning("nemotron3: cửa sổ %.0f-%.0f s vẫn dùng hết %d kênh (không chia nhỏ hơn %.0f s)",
                            a, b, self.n_channels, self.min_window_s)
            done.append(((a, b), turns, prob, active))
            if total:
                progress(min(0.8, 0.8 * b / total), "Đang tìm đoạn có người nói")
        return sorted(done, key=lambda w: w[0])

    def _embed(self, wav: Any, spans: list[tuple[float, float]]) -> Any:
        """Embedding TitaNet trung bình (trọng số thời lượng, chuẩn hoá L2) của các đoạn; không có đoạn thì
        None."""
        import numpy as np
        import torch

        if not spans:
            return None
        model = self._load_embedder()
        acc = None
        with torch.inference_mode():
            for a, b in spans:
                seg = wav[int(round(a * SAMPLE_RATE)):int(round(b * SAMPLE_RATE))]
                emb, _ = model.infer_segment(np.ascontiguousarray(seg, dtype=np.float32))
                v = emb.detach().float().cpu().numpy().reshape(-1)
                v = v / (np.linalg.norm(v) or 1.0) * (b - a)
                acc = v if acc is None else acc + v
        norm = float(np.linalg.norm(acc)) if acc is not None else 0.0
        return acc / norm if norm > 0 else None

    def _link(self, wav: Any, windows: list[tuple[tuple[float, float], list[SpeakerTurn], Any, int]],
              max_speakers: int | None) -> list[SpeakerTurn]:
        bounds = [w[0] for w in windows]
        per_window = [w[1] for w in windows]
        nodes = []
        for i, turns in enumerate(per_window):
            for lab in sorted({t.label for t in turns}):
                weight = sum(t.end - t.start for t in turns if t.label == lab)
                emb = self._embed(wav, embedding_spans(turns, lab))
                nodes.append(Node(key=f"w{i}:{lab}", window=i, emb=emb, weight=weight))
        must = overlap_links(per_window, bounds)
        mapping = link_speakers(nodes, must, self.link_threshold)
        if max_speakers is not None and int(max_speakers) >= 1:
            mapping = limit_clusters(mapping, nodes, int(max_speakers))
        log.info("nemotron3: %d cửa sổ, %d nhãn cục bộ, %d cặp nối theo vùng chồng -> %d người nói",
                 len(windows), len(nodes), len(must), len(set(mapping.values())))
        return stitch(per_window, bounds, mapping)

    @staticmethod
    def _read(path: Path) -> Any:
        """WAV -> numpy float32 16 kHz mono (stems/vocals.wav 44,1 kHz stereo được đổi trong bộ nhớ)."""
        import numpy as np
        import soundfile as sf

        wav, sr = sf.read(str(path), dtype="float32", always_2d=True)
        mono = np.ascontiguousarray(wav.mean(axis=1, dtype=np.float32))
        if sr != SAMPLE_RATE:
            import torch
            import torchaudio.functional as F

            mono = F.resample(torch.from_numpy(mono), int(sr), SAMPLE_RATE).numpy()
        return np.ascontiguousarray(mono, dtype=np.float32)


def parse_segment(seg: Any, duration: float) -> SpeakerTurn | None:
    """"begin end speaker_<k>" (chuỗi) hoặc (begin, end, k) -> SpeakerTurn kẹp trong [0, duration]."""
    if isinstance(seg, str):
        parts = seg.split()
        if len(parts) < 3:
            return None
        start, end, label = float(parts[0]), float(parts[1]), parts[2]
    else:
        start, end, label = float(seg[0]), float(seg[1]), f"speaker_{int(seg[2])}"
    start, end = max(0.0, start), min(end, duration)
    return SpeakerTurn(start=start, end=end, label=label) if end > start else None


def _prob_matrix(prob: Any) -> Any:
    import numpy as np

    arr = prob.detach().float().cpu().numpy() if hasattr(prob, "detach") else np.asarray(prob, dtype=float)
    return arr.reshape(-1, arr.shape[-1])


def limit_speakers(turns: list[SpeakerTurn], prob: Any, k: int, duration: float) -> list[SpeakerTurn]:
    """Giữ k nhãn nói nhiều nhất; lượt của nhãn khác chuyển sang nhãn được giữ có xác suất trung bình cao nhất
    trên các khung của lượt (kênh speaker_<i> là cột i của prob [frames, kênh])."""
    totals: dict[str, float] = {}
    for t in turns:
        totals[t.label] = totals.get(t.label, 0.0) + t.end - t.start
    if len(totals) <= k:
        return turns
    keep = sorted(totals, key=lambda lab: (-totals[lab], lab))[:k]
    arr = _prob_matrix(prob)
    frames = arr.shape[0]
    step = duration / frames if frames else 0.0
    cols = {lab: int(lab.rsplit("_", 1)[1]) for lab in keep if lab.rsplit("_", 1)[-1].isdigit()}
    out = []
    for t in turns:
        if t.label in keep:
            out.append(t)
            continue
        best = keep[0]
        if step > 0 and cols:
            a, b = int(t.start / step), max(int(t.start / step) + 1, int(round(t.end / step)))
            window = arr[a:min(b, frames)]
            if len(window):
                best = max(cols, key=lambda lab: (float(window[:, cols[lab]].mean()), -keep.index(lab)))
        out.append(SpeakerTurn(start=t.start, end=t.end, label=best))
    return out


def active_channels(prob: Any) -> int:
    """Số kênh có xác suất đỉnh vượt ACTIVE_PROB; prob là Tensor/ndarray [1, frames, kênh] hoặc
    [frames, kênh]."""
    arr = _prob_matrix(prob)
    return int((arr.max(axis=0) > ACTIVE_PROB).sum()) if arr.size else 0


__all__ = ["Nemotron3Diarizer", "active_channels", "limit_speakers", "parse_segment"]
