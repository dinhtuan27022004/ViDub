"""Adapter diarize.moss: nhận ra ai đang nói bằng OpenMOSS-Team/MOSS-Transcribe-Diarize (0,9B, Apache-2.0),
model chép lời + gán người nói + mốc thời gian trong một lượt cho cả file. Chạy trong venv "moss"
(Python 3.12, transformers 5.20, gói moss-transcribe-diarize ghim commit GitHub; docs/adr/1005).

API đọc ngày 17/10/2026 (moss-transcribe-diarize e3bdd93f, transformers 5.20.1, model revision 704aa4a9):
  AutoModelForCausalLM.from_pretrained(<thư mục>, trust_remote_code=True, dtype="auto",
      attn_implementation="sdpa").to(dtype).to(device).eval();  AutoProcessor.from_pretrained(<thư mục>,
      trust_remote_code=True). Mã model nằm cùng thư mục trọng số nên nạp được với HF_HUB_OFFLINE=1.
  moss_transcribe_diarize.inference_utils.build_transcription_messages(<đường dẫn audio>) dùng prompt mặc định
      (tiếng Trung: mỗi đoạn mở bằng mốc bắt đầu và nhãn [S01], [S02]…, đóng bằng mốc kết thúc);
      generate_transcription(model, processor, messages, max_new_tokens, do_sample=False, device, dtype)
      -> {"text": "[5.84][S01] Get us out of here![7.56][7.56][S02] ...", ...}. Processor tự đọc file và đổi
      về 16 kHz mono; nhận tới khoảng 90 phút mỗi lượt (video ViDub tối đa 30 phút, docs/adr/0999).
  Nhãn S01, S02… chỉ có nghĩa trong một file, đặt theo thứ tự xuất hiện; model không nhận số người nói.
Adapter chỉ dùng mốc thời gian và nhãn người nói làm lượt nói (SpeakerTurn); lời model chép KHÔNG thay lời của
khâu asr (chưa đo độ đúng chép lời). Mốc tự đọc bằng parse_turns (không cần gói moss) để test chạy trong venv
core. Số đo: bench Ninjago nhãn tay (17/10/2026) đúng người nói theo câu 76,5% trên stems/vocals.wav, so với
40,5% của community-1 và 54,4% của Nemotron-3; khoảng 72 s cho 21 phút audio, đỉnh 4,2 GB VRAM (bf16).
"""

from __future__ import annotations

import logging
import os
import re
from pathlib import Path
from typing import Any

from dubcore.adapters.diarize.pyannote import make_exclusive, merge_turns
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

REQUIRED_FILES = ("config.json", "modeling_moss_transcribe_diarize.py",
                  "processing_moss_transcribe_diarize.py")
# Mỗi đoạn: [mốc bắt đầu][Sxx] lời [mốc kết thúc]. Mốc có nhãn người nói ngay sau là mốc bắt đầu, còn lại là
# mốc kết thúc của đoạn đang mở.
_MARK_RE = re.compile(r"\[(\d+(?:\.\d+)?)\](?:\[(S\d+)\])?")
MIN_TURN_S = 0.05


def parse_turns(text: str, duration: float | None = None) -> list[SpeakerTurn]:
    """Kết quả MOSS -> lượt nói. Đọc tuần tự các mốc: đoạn đang mở mà gặp mốc bắt đầu mới (thiếu mốc kết thúc)
    thì đóng tại mốc đó; đoạn cuối không có mốc kết thúc bị bỏ. Bỏ đoạn mốc ngược hoặc ngắn hơn 50 ms; kẹp vào
    [0, duration] khi biết độ dài."""
    turns: list[SpeakerTurn] = []

    def emit(s: float, e: float, spk: str) -> None:
        if duration is not None:
            s, e = max(0.0, min(s, duration)), max(0.0, min(e, duration))
        if e - s >= MIN_TURN_S:
            turns.append(SpeakerTurn(start=round(s, 3), end=round(e, 3), label=spk))

    cur: tuple[float, str] | None = None
    for m in _MARK_RE.finditer(text or ""):
        t, spk = float(m.group(1)), m.group(2)
        if spk:                                   # mốc bắt đầu
            if cur is not None:
                emit(cur[0], t, cur[1])
            cur = (t, spk)
        elif cur is not None:                     # mốc kết thúc
            emit(cur[0], t, cur[1])
            cur = None
    turns.sort(key=lambda t: (t.start, t.end, t.label))
    return turns


def limit_speakers(turns: list[SpeakerTurn], k: int) -> list[SpeakerTurn]:
    """Giữ k người nói nhiều nhất; lượt của người khác gán cho người được giữ có lượt gần nhất theo thời gian
    (MOSS không trả xác suất từng người nên không chọn theo độ tin cậy được)."""
    talk: dict[str, float] = {}
    for t in turns:
        talk[t.label] = talk.get(t.label, 0.0) + t.end - t.start
    if len(talk) <= k:
        return list(turns)
    keep = set(sorted(talk, key=lambda lab: (-talk[lab], lab))[:k])
    kept = [t for t in turns if t.label in keep]
    out: list[SpeakerTurn] = []
    for t in turns:
        if t.label in keep:
            out.append(t)
            continue
        mid = (t.start + t.end) / 2
        near = min(kept, key=lambda o: (max(o.start - mid, mid - o.end, 0.0), o.start))
        out.append(SpeakerTurn(start=t.start, end=t.end, label=near.label))
    return out


@register(Stage.DIARIZE, "moss", venv="moss")
class MossDiarizer(AdapterBase):
    """MOSS-Transcribe-Diarize một lượt cho cả file; chỉ lấy lượt nói và nhãn người nói."""

    def __init__(self, model: str = "/data/models/moss-transcribe-diarize", device: str = "cuda",
                 exclusive: bool = True, max_new_tokens: int = 32768, ref_min_s: float = 4.0,
                 ref_max_s: float = 10.0, ref_min_confidence: float = 0.7,
                 cpu_threads: int | None = None) -> None:
        problems: list[str] = []
        if not isinstance(model, str) or not model:
            problems.append(f"model phải là thư mục chứa trọng số và mã model, nhận {model!r}")
        if not isinstance(device, str) or not (device == "cpu" or device.startswith("cuda")):
            problems.append(f"device phải là cpu hoặc cuda[:n], nhận {device!r}")
        if not isinstance(exclusive, bool):
            problems.append(f"exclusive phải là true/false, nhận {exclusive!r}")
        if not isinstance(max_new_tokens, int) or isinstance(max_new_tokens, bool) or max_new_tokens < 256:
            problems.append(f"max_new_tokens phải là số nguyên >= 256, nhận {max_new_tokens!r}")
        if not (isinstance(ref_min_s, (int, float)) and isinstance(ref_max_s, (int, float))
                and 0 < ref_min_s <= ref_max_s):
            problems.append(f"cần 0 < ref_min_s <= ref_max_s, nhận {ref_min_s!r}, {ref_max_s!r}")
        if not isinstance(ref_min_confidence, (int, float)) or not 0.0 <= ref_min_confidence <= 1.0:
            problems.append(f"ref_min_confidence phải trong [0; 1], nhận {ref_min_confidence!r}")
        if cpu_threads is not None and (not isinstance(cpu_threads, int) or isinstance(cpu_threads, bool)
                                        or cpu_threads < 1):
            problems.append(f"cpu_threads phải là số nguyên >= 1 hoặc bỏ trống, nhận {cpu_threads!r}")
        if problems:
            raise AdapterError("INVALID_ADAPTER_PARAMS", "moss: " + "; ".join(problems))
        self.model = model
        self.device = device
        self.exclusive = exclusive
        self.max_new_tokens = int(max_new_tokens)
        self.cpu_threads = cpu_threads            # chỉ có tác dụng khi chạy CPU (docs/adr/0705)
        # Ba tham số mẫu giọng do khâu diarize đọc từ params (dubcore.audio.refs.extract_ref_samples).
        self.ref_min_s = float(ref_min_s)
        self.ref_max_s = float(ref_max_s)
        self.ref_min_confidence = float(ref_min_confidence)
        gpu = device.startswith("cuda")
        self.capabilities = Capabilities(
            languages=frozenset({"en", "zh"}),     # model 50+ ngôn ngữ; khai báo theo hệ thống
            sample_rate=None,
            vram_gb=4.5 if gpu else 0.0,           # đo trên Ninjago 21 phút: đỉnh 4,2 GB (bf16)
            needs_gpu=gpu,
            license="OpenMOSS-Team/MOSS-Transcribe-Diarize Apache-2.0",
            notes=("Chép lời và gán người nói một lượt cho cả file (tới khoảng 90 phút), không giới hạn số "
                   "người nói. Chỉ dùng mốc và nhãn người nói; lời vẫn lấy từ khâu asr. Bỏ qua min_speakers. "
                   "Chế độ exclusive: mỗi thời điểm một người nói. Nạp offline từ thư mục cục bộ."),
        )
        self._model: Any = None
        self._processor: Any = None
        self._dtype: Any = None

    # ---- vòng đời ----

    def load(self) -> None:
        if self._model is None:
            self.wrap_load(self._load)  # lỗi nạp -> MODEL_LOAD_FAILED; OOM để dubcore.run đổi mã 10

    def _model_dir(self) -> Path:
        path = Path(self.model)
        missing = [f for f in REQUIRED_FILES if not (path / f).is_file()]
        if not path.is_dir() or missing or not any(path.glob("*.safetensors")):
            raise AdapterError("MODEL_LOAD_FAILED",
                               f"moss: thư mục {path} thiếu {', '.join(missing) or 'trọng số .safetensors'} "
                               "(scripts/fetch_models.py --only moss-transcribe-diarize)")
        return path

    def _load(self) -> None:
        path = self._model_dir()
        os.environ.setdefault("HF_HUB_OFFLINE", "1")
        import torch
        from transformers import AutoModelForCausalLM, AutoProcessor

        if self.device.startswith("cuda") and not torch.cuda.is_available():
            raise AdapterError("MODEL_LOAD_FAILED", f"moss: device {self.device} nhưng máy không có CUDA")
        if self.device == "cpu" and self.cpu_threads:
            torch.set_num_threads(self.cpu_threads)   # mỗi khâu một tiến trình: không ảnh hưởng khâu khác
        self._dtype = torch.bfloat16 if self.device.startswith("cuda") else torch.float32
        model = AutoModelForCausalLM.from_pretrained(str(path), trust_remote_code=True, dtype="auto",
                                                     attn_implementation="sdpa")
        self._model = model.to(dtype=self._dtype).to(torch.device(self.device)).eval()
        self._processor = AutoProcessor.from_pretrained(str(path), trust_remote_code=True)

    def unload(self) -> None:
        self._model = None
        self._processor = None
        free_cuda()

    # ---- tách người nói ----

    def diarize(self, audio: Path, min_speakers: int | None, max_speakers: int | None,
                progress: ProgressFn) -> list[SpeakerTurn]:
        if self._model is None:
            raise AdapterError("MODEL_NOT_LOADED", "gọi load() trước")
        audio = Path(audio)
        if not audio.is_file():
            raise AdapterError("FFMPEG_FAILED", f"moss: không có file audio {audio}")
        if min_speakers is not None:
            log.info("moss: bỏ qua min_speakers=%s (model tự đếm người nói)", min_speakers)
        import soundfile as sf
        import torch
        from moss_transcribe_diarize.inference_utils import (
            build_transcription_messages,
            generate_transcription,
        )

        duration = float(sf.info(str(audio)).duration)
        if duration <= 0:
            return []
        progress(0.0, "Đang nghe cả phim để nhận ra ai đang nói")
        with torch.inference_mode():
            messages = build_transcription_messages(str(audio))
            res = generate_transcription(self._model, self._processor, messages,
                                         max_new_tokens=self.max_new_tokens, do_sample=False,
                                         device=torch.device(self.device), dtype=self._dtype)
        text = res.get("text", "") if isinstance(res, dict) else str(res)
        turns = parse_turns(text, duration)
        if not turns and text.strip():
            log.warning("moss: không đọc được đoạn nào từ kết quả (%d ký tự, đầu: %r)", len(text), text[:120])
        if max_speakers is not None and int(max_speakers) >= 1:
            turns = limit_speakers(turns, int(max_speakers))
        if self.exclusive:
            turns = merge_turns(make_exclusive(turns))
        n = len({t.label for t in turns})
        progress(1.0, f"Đã nhận ra {n} người nói")
        log.info("moss: %d người nói, %d lượt (%s, exclusive=%s)", n, len(turns), self.device, self.exclusive)
        return turns


__all__ = ["MossDiarizer", "limit_speakers", "parse_turns"]
