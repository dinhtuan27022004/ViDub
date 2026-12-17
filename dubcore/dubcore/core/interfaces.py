"""Hợp đồng chung cho mọi adapter (chốt ở đầu GĐ1; cả nhóm duyệt).

Đây là bản triển khai của code khung ``dubcore/core/interfaces.py`` trong kế hoạch; ``dubcore.types``
là bí danh của module này để code khung chạy nguyên văn (docs/dev/conventions.md mục 2).
Chỉ dùng thư viện chuẩn: API, orchestrator và runner import được mà không cần torch.

Phần cuối file (sau dấu "Bổ sung ngoài code khung") thêm StageError và chữ ký điểm vào của khâu,
tác vụ lẻ và nghe thử theo mục "Giao diện nội bộ giữa các module" (xem docs/adr/0103, 0106).
"""

from __future__ import annotations

import gc
import sys
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable, ClassVar, Mapping, Protocol, Sequence, runtime_checkable

INTERFACE_VERSION = "1.0"
ProgressFn = Callable[[float, str], None]  # (tỉ lệ 0..1, thông điệp ngắn)


class Stage(str, Enum):
    EXTRACT = "extract"      # ffmpeg: audio/source_16k.wav, source_44k.wav, thumbnail.jpg (canon mục 2)
    SEPARATE = "separate"
    ASR = "asr"
    ALIGN = "align"          # bước con của khâu asr, chạy cùng tiến trình
    DIARIZE = "diarize"
    TRANSLATE = "translate"
    TTS = "tts"
    MIX = "mix"


class DurationControl(str, Enum):
    NONE = "none"                      # không có núm điều khiển
    SPEED = "speed"                    # hệ số tốc độ nói, > 1 là nhanh hơn; speed = 1 / duration_factor
    TOTAL_DURATION = "total_duration"  # đặt thẳng thời lượng câu sinh (giây)
    TOKENS = "tokens"                  # ép số token âm; adapter tự đổi giây sang token


class AdapterError(RuntimeError):
    """Lỗi có mã riêng của adapter. dubcore.run đổi sang mã lỗi khâu canon bằng stage_error()."""

    def __init__(self, code: str, message: str = "", **details: Any) -> None:
        super().__init__(f"{code}: {message}" if message else code)
        self.code = code
        self.details = details


# Tác vụ lẻ (canon mục 10, 13): python -m dubcore.run synthesize|retranslate|shorten --segments seg_00012,...
# address_suggest chạy cho cả job (không cần --segments), sau POST /speakers/confirm.
TASK_STAGE: dict[str, Stage] = {"synthesize": Stage.TTS, "retranslate": Stage.TRANSLATE,
                                "address_suggest": Stage.TRANSLATE, "shorten": Stage.TRANSLATE}


def as_stage(name: Stage | str) -> Stage:
    """Tên khâu hoặc tên tác vụ lẻ -> Stage."""
    if isinstance(name, Stage):
        return name
    if name in TASK_STAGE:
        return TASK_STAGE[name]
    try:
        return Stage(name)
    except ValueError:
        raise AdapterError("INVALID_ADAPTER_PARAMS", f"không có khâu {name}") from None


# ---- Mã lỗi (canon mục 6, 18, 19) ----
# Mã lỗi khâu và mã thoát của python -m dubcore.run. WORKER_LOST (mất heartbeat) và STAGE_TIMEOUT
# (quá timeout_s của khâu) do orchestrator và runner tự đặt, tiến trình con không trả về.
# Mã thoát OOM là 10 theo bảng này, không phải 75 như mục "Chạy model trên GPU" (docs/adr/0100).
STAGE_EXIT_CODES: dict[str, int] = {
    "GPU_OUT_OF_MEMORY": 10,
    "MODEL_LOAD_FAILED": 11,
    "NO_SPEECH_DETECTED": 12,
    "LANGUAGE_NOT_SUPPORTED": 13,
    "FFMPEG_FAILED": 14,
    "TTS_FAILED": 15,
}
EXIT_UNEXPECTED = 1
# ĐỀ XUẤT bổ sung canon mục 6 (chờ nhóm duyệt ở đầu GĐ1): lỗi không lường trước ở khâu khác tts.
UNEXPECTED_STAGE_CODE = "STAGE_FAILED"

# Mã riêng của adapter -> mã lỗi khâu. Mã gốc luôn giữ trong error.details.adapter_code.
ADAPTER_TO_STAGE: dict[str, str] = {
    "GPU_OUT_OF_MEMORY": "GPU_OUT_OF_MEMORY",
    "MODEL_LOAD_FAILED": "MODEL_LOAD_FAILED",
    "ADAPTER_NOT_FOUND": "MODEL_LOAD_FAILED",
    "INVALID_ADAPTER_PARAMS": "MODEL_LOAD_FAILED",
    "MODEL_NOT_LOADED": "MODEL_LOAD_FAILED",
    "STAGE_MODULE_NOT_FOUND": "MODEL_LOAD_FAILED",  # bổ sung: venv thiếu module khâu (docs/adr/0103)
    "NO_SPEECH_DETECTED": "NO_SPEECH_DETECTED",
    "LANGUAGE_NOT_SUPPORTED": "LANGUAGE_NOT_SUPPORTED",
    "FFMPEG_FAILED": "FFMPEG_FAILED",
    "REF_TEXT_REQUIRED": "TTS_FAILED",
    "DURATION_STRATEGY_UNSUPPORTED": "TTS_FAILED",
    "DURATION_CONTROL_UNSUPPORTED": "TTS_FAILED",
    "INVALID_TARGET_DURATION": "TTS_FAILED",
    "INVALID_DURATION_FACTOR": "TTS_FAILED",
    "EMPTY_AUDIO": "TTS_FAILED",
    "TTS_FAILED": "TTS_FAILED",
}
# Ở khâu tts, LANGUAGE_NOT_SUPPORTED nghĩa là adapter không đọc được văn bản cần sinh, không phải
# ngôn ngữ nguồn sai, nên đổi sang TTS_FAILED để web không gợi ý chọn lại ngôn ngữ nguồn.
_TTS_REMAP = {"LANGUAGE_NOT_SUPPORTED": "TTS_FAILED", "NO_SPEECH_DETECTED": "TTS_FAILED"}


def is_oom(exc: BaseException) -> bool:
    """Nhận OOM mà không import torch: torch.cuda.OutOfMemoryError hoặc thông điệp CUDA kiểu cũ."""
    return type(exc).__name__ == "OutOfMemoryError" or "CUDA out of memory" in str(exc)


def stage_error(stage: Stage | str, exc: BaseException) -> tuple[dict[str, Any], int]:
    """Ngoại lệ -> (error theo định dạng canon mục 6, mã thoát). Chỉ dubcore.run gọi hàm này."""
    st = as_stage(stage)
    details: dict[str, Any] = {}
    if is_oom(exc):
        adapter_code = "GPU_OUT_OF_MEMORY"
    elif isinstance(exc, AdapterError):
        adapter_code, details = exc.code, dict(exc.details)
    else:
        adapter_code = type(exc).__name__  # lỗi không lường trước, ví dụ KeyError
    code = ADAPTER_TO_STAGE.get(adapter_code)
    if isinstance(exc, StageError) and not is_oom(exc):
        # Khâu đã phân loại bằng mã khâu canon; mã gốc của adapter (nếu có) nằm sẵn trong details.
        code = exc.code
        adapter_code = str(details.pop("adapter_code", exc.code))
    if st is Stage.TTS:
        code = _TTS_REMAP.get(code, code) if code else "TTS_FAILED"
    elif code is None:
        code = UNEXPECTED_STAGE_CODE
    details["adapter_code"] = adapter_code
    error = {"code": code, "message": str(exc)[:500], "details": details}
    return error, STAGE_EXIT_CODES.get(code, EXIT_UNEXPECTED)


@dataclass(frozen=True)
class Capabilities:
    languages: frozenset[str]          # ISO 639-1: audio vào (asr) hoặc văn bản vào (tts)
    sample_rate: int | None = None     # Hz audio ra; None nếu khâu không ra audio
    vram_gb: float = 0.0               # đỉnh VRAM ở profile gpu12; 0 = chạy CPU
    vram_measured: bool = False        # True khi đã đo: NVML toàn GPU trừ mức nền (canon mục 18)
    needs_gpu: bool = False
    license: str = "unknown"
    notes: str = ""


@dataclass(frozen=True)
class TTSCapabilities(Capabilities):
    clone: bool = False                # nhân bản giọng từ mẫu
    clone_per_line: bool = False       # voice_mode clone_per_line: mỗi câu lấy đoạn gốc của chính câu làm mẫu
    needs_ref_text: bool = False       # cần văn bản đúng của mẫu (F5-TTS)
    duration_controls: frozenset[DurationControl] = frozenset({DurationControl.NONE})
    speed_range: tuple[float, float] | None = None   # khoảng speed adapter chấp nhận
    duration_embedding: bool = False   # mức 3: chỉ checkpoint fine-tune có embedding thời lượng
    max_ref_seconds: float | None = None
    seed_deterministic: bool = True
    # nhận mẫu cảm xúc tách khỏi mẫu giọng (IndexTTS2 emo_audio_prompt): khâu tts gửi đoạn gốc của câu qua
    # TTSRequest.extra[EMOTION_REF_KEY] để giọng Việt theo cảm xúc diễn viên (docs/adr/1020)
    emotion_ref: bool = False


@dataclass(frozen=True)
class TranslateCapabilities(Capabilities):
    target_languages: frozenset[str] = frozenset({"vi"})
    uses_context: bool = False         # dịch theo lô, có câu trước và sau
    respects_max_chars: bool = False   # làm theo ngân sách độ dài (vi_max_syllables, trước là vi_max_chars)
    uses_address: bool = False         # đưa được ngữ cảnh xưng hô vào prompt (qwen: True, nllb200: False)


@dataclass
class Word:
    text: str
    start: float
    end: float
    score: float | None = None


@dataclass
class Segment:
    id: int                            # trường "id" số trong job.json
    start: float
    end: float
    text: str                          # câu gốc en/zh
    words: list[Word] = field(default_factory=list)
    speaker: str | None = None         # "SPK_0"
    vi: str | None = None
    asr_confidence: float | None = None

    @property
    def duration(self) -> float:
        return self.end - self.start


@dataclass
class ExtractResult:
    audio_16k: Path                    # audio/source_16k.wav, mono, cho ASR
    audio_44k: Path                    # audio/source_44k.wav, cho Demucs
    duration: float
    has_video: bool
    thumbnail: Path | None = None      # audio/thumbnail.jpg khi có video
    preview: Path | None = None        # bản xem trước 480p cho web (khâu đặt về input/source_preview.mp4)


@dataclass
class AsrResult:
    segments: list[Segment]
    language: str
    language_prob: float


@dataclass
class SpeakerTurn:
    start: float
    end: float
    label: str                         # nhãn thô; khâu diarize đổi về SPK_n


@dataclass
class SeparationResult:
    vocals: Path
    background: Path


@dataclass
class TranslateItem:
    id: int
    text: str
    max_chars: int                     # vi_max_chars do backend tính
    speaker: str | None = None
    addressee: str | None = None       # segments[].addressee: speaker_id hoặc "all"
    address_term: str | None = None    # từ gọi của cặp (speaker -> addressee) trong address_matrix
    self_term: str | None = None       # từ tự xưng của speaker (một giá trị mỗi nhân vật)
    max_syllables: int | None = None   # vi_max_syllables: ngân sách theo âm tiết (docs/adr/0993)
    min_syllables: int | None = None   # vi_min_syllables: câu dịch nên lấp khoảng thời gian câu gốc
    target_syllables: int | None = None  # số âm tiết đọc vừa hết thời gian nói thật (docs/adr/1008)


@dataclass
class AddressSuggestion:
    addressee: dict[int, str]          # id câu -> speaker_id hoặc "all"
    relation: dict[str, dict[str, str]]  # speaker_id -> {age_group, gender, role}
    terms: dict[tuple[str, str], str]  # (from, to) -> từ gọi gợi ý
    self_terms: dict[str, str]         # speaker_id -> từ tự xưng, mặc định "tôi"


@dataclass
class VoiceRef:
    wav_path: Path
    text: str = ""                     # văn bản đúng của mẫu, ngôn ngữ của mẫu (từ words của ASR)
    lang: str = "vi"
    duration: float = 0.0


# TTSRequest.extra của adapter có capabilities.emotion_ref (docs/adr/1020): đường dẫn mẫu cảm xúc (str, thường
# là refs/emo/{idx}.wav cắt từ vocals của chính câu) và mức theo cảm xúc đó (0–1; 0 = theo mẫu giọng).
EMOTION_REF_KEY = "emotion_ref"
EMOTION_ALPHA_KEY = "emotion_alpha"
# TTSRequest.extra: đổi tham số lấy mẫu của riêng lần sinh này, ví dụ {"temperature": 0.5} khi nghe lại thấy
# đọc sai và sinh lại (docs/adr/1027). Adapter không dùng thì bỏ qua.
GENERATION_KEY = "generation"
# TTSRequest.extra của IndexTTS 2.x: vector 8 cảm xúc [vui, giận, buồn, sợ, ghê, u sầu, ngạc nhiên, bình
# thản], mỗi số 0–1, tổng không quá 0,8 sau khi adapter áp hệ số lệch của upstream. Dùng cho đọc kịch bản
# quảng cáo (dubcore.voiceover): nhấn phần khuyến mại bằng sắc thái phấn khởi mà không cần mẫu cảm xúc riêng.
EMOTION_VECTOR_KEY = "emotion_vector"


@dataclass
class TTSRequest:
    text: str
    out_path: Path
    lang: str = "vi"
    ref: VoiceRef | None = None
    control: DurationControl = DurationControl.NONE
    speed: float = 1.0
    target_duration: float | None = None
    use_duration_embedding: bool = False
    seed: int | None = None
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class TTSResult:
    wav_path: Path
    duration: float
    sample_rate: int
    control: DurationControl
    speed: float = 1.0
    target_duration: float | None = None
    seed: int | None = None
    attempts: int = 1
    strategy: str = "none"
    # Khoá meta do DurationController ghi: native_target, implied_speed, stretch, total_speedup,
    # fit_error, too_long, duration_factor. Khâu tts chép vào seg["tts"] trong job.json.
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class MixClip:
    wav_path: Path
    start: float
    target_duration: float
    pre_speedup: float = 1.0           # = tts.meta.total_speedup: phần tăng tốc đã dùng ở khâu tts


@dataclass
class MixInput:
    background: Path
    clips: list[MixClip]
    out_audio: Path
    video: Path | None = None
    out_video: Path | None = None
    ducking_db: float = -12.0
    max_total_speedup: float = 1.3     # ngân sách chung tts + mix (canon mục 18)
    loudnorm_i: float = -16.0          # LUFS (canon mục 18)
    subtitles: Path | None = None


@runtime_checkable
class Adapter(Protocol):
    name: ClassVar[str]
    stage: ClassVar[Stage]
    capabilities: Capabilities

    def load(self) -> None: ...
    def unload(self) -> None: ...


@runtime_checkable
class Extractor(Adapter, Protocol):
    def extract(self, media: Path, out_dir: Path, progress: ProgressFn) -> ExtractResult: ...


@runtime_checkable
class Separator(Adapter, Protocol):
    def separate(self, audio: Path, out_dir: Path, progress: ProgressFn) -> SeparationResult: ...


@runtime_checkable
class ASR(Adapter, Protocol):
    def transcribe(self, audio: Path, language: str | None, progress: ProgressFn) -> AsrResult: ...


@runtime_checkable
class Aligner(Adapter, Protocol):
    def align(self, audio: Path, segments: list[Segment], language: str,
              progress: ProgressFn) -> list[Segment]: ...


@runtime_checkable
class Diarizer(Adapter, Protocol):
    def diarize(self, audio: Path, min_speakers: int | None, max_speakers: int | None,
                progress: ProgressFn) -> list[SpeakerTurn]: ...


@runtime_checkable
class Translator(Adapter, Protocol):
    capabilities: TranslateCapabilities

    def translate(self, items: Sequence[TranslateItem], src_lang: str,
                  glossary: Sequence[tuple[str, str]], progress: ProgressFn) -> list[str]: ...
    # uses_address=False (nllb200) thì bỏ qua addressee/address_term/self_term.


@runtime_checkable
class AddressSuggester(Translator, Protocol):
    """Protocol riêng cho tác vụ address_suggest và shorten; chỉ qwen25_hf, qwen25_gguf cài.
    Tách khỏi Translator để nllb200 không phải cài hàm giả."""

    def suggest_address(self, items: Sequence[TranslateItem], speakers: Sequence[str], src_lang: str,
                        progress: ProgressFn) -> AddressSuggestion: ...
    def shorten(self, items: Sequence[TranslateItem], current_vi: Sequence[str],
                progress: ProgressFn) -> list[str]: ...   # giữ từ gọi/tự xưng, nằm trong max_chars


@runtime_checkable
class TTSAdapter(Adapter, Protocol):
    capabilities: TTSCapabilities

    def synthesize(self, req: TTSRequest) -> TTSResult: ...


@runtime_checkable
class Mixer(Adapter, Protocol):
    def mix(self, inp: MixInput, progress: ProgressFn) -> Path: ...


def free_cuda() -> None:
    """Dọn VRAM nếu torch đã được nạp; không tự import torch."""
    gc.collect()
    torch = sys.modules.get("torch")
    if torch is not None and torch.cuda.is_available():
        torch.cuda.empty_cache()


class AdapterBase:
    """Lớp cha tiện dụng. name và stage do @register gán. Dùng được với with."""

    name: ClassVar[str] = ""
    stage: ClassVar[Stage]

    def load(self) -> None:
        raise NotImplementedError

    def unload(self) -> None:
        free_cuda()

    def wrap_load(self, fn: Callable[[], None]) -> None:
        """Chạy phần nạp thật. Lỗi bất kỳ (RuntimeError size mismatch, ImportError...) thành
        MODEL_LOAD_FAILED; OOM giữ nguyên để dubcore.run đổi thành mã thoát 10."""
        try:
            fn()
        except Exception as e:
            self.unload()
            if is_oom(e) or isinstance(e, AdapterError):
                raise
            raise AdapterError("MODEL_LOAD_FAILED", f"{self.name}: {type(e).__name__}: {e}") from e

    def __enter__(self) -> AdapterBase:
        self.load()
        return self

    def __exit__(self, *exc: object) -> None:
        self.unload()


# Đã chạy thử trong bộ nhớ (Python 3.11): stage_error("tts", OutOfMemoryError) -> GPU_OUT_OF_MEMORY, mã 10;
# stage_error("synthesize", AdapterError("REF_TEXT_REQUIRED")) -> TTS_FAILED, mã 15, details.adapter_code
# giữ mã gốc; LANGUAGE_NOT_SUPPORTED ở asr -> mã 13, ở tts -> TTS_FAILED; KeyError ở separate ->
# STAGE_FAILED (đề xuất), mã 1; wrap_load đổi RuntimeError "size mismatch" thành MODEL_LOAD_FAILED và để
# OOM lọt ra nguyên lớp. Kiểm lại trong dubcore/tests/test_core_errors.py.


# =====================================================================================================
# Bổ sung ngoài code khung (mục "Giao diện nội bộ giữa các module"; docs/adr/0103, 0106)
# =====================================================================================================

class StageError(AdapterError):
    """Lỗi đã phân loại của khâu: StageError(code, message, details) với code là mã lỗi khâu canon
    (MODEL_LOAD_FAILED, NO_SPEECH_DETECTED, LANGUAGE_NOT_SUPPORTED, FFMPEG_FAILED, TTS_FAILED) hoặc mã
    khâu riêng như ADDRESS_MATRIX_NOT_APPROVED. stage_error() giữ nguyên code (ở khâu tts vẫn áp quy tắc
    đổi LANGUAGE_NOT_SUPPORTED/NO_SPEECH_DETECTED sang TTS_FAILED); details.adapter_code mặc định là code."""

    def __init__(self, code: str, message: str = "", details: Mapping[str, Any] | None = None,
                 **extra: Any) -> None:
        super().__init__(code, message, **{**dict(details or {}), **extra})


@runtime_checkable
class TaskProgress(Protocol):
    """Kênh tiến độ đưa cho tác vụ lẻ và nghe thử. Gọi như ProgressFn để báo tiến độ chung, và báo kết
    quả từng câu (segment_done, segment_failed) hoặc từng mục nghe thử (task_done, task_failed).
    error là dict {code, message, details} lấy từ stage_error()."""

    def __call__(self, fraction: float, message: str | None = None) -> None: ...
    def segment_done(self, segment_id: str, task_id: str | None = None, **extra: Any) -> None: ...
    def segment_failed(self, segment_id: str, error: Mapping[str, Any],
                       task_id: str | None = None) -> None: ...
    def task_done(self, task_id: str, **extra: Any) -> None: ...
    def task_failed(self, task_id: str, error: Mapping[str, Any]) -> None: ...
    def metrics(self, **values: Any) -> None: ...


# Điểm vào mà dubcore.run gọi (bảng trong dubcore.core.stage_api):
#   khâu:      run(job_dir, cfg, progress) -> None
#   tác vụ lẻ: run_task(task, job_dir, cfg, segment_ids, progress) -> TaskOutcome | Mapping | None
#   nghe thử:  run_preview(task_file, cfg, progress) -> Mapping | None
StageRunFn = Callable[[Path, dict[str, Any], ProgressFn], None]
TaskRunFn = Callable[[str, Path, dict[str, Any], list[str], TaskProgress], Any]
PreviewRunFn = Callable[[Path, dict[str, Any], TaskProgress], Any]


__all__ = [
    "ADAPTER_TO_STAGE", "ASR", "EMOTION_ALPHA_KEY", "EMOTION_REF_KEY", "EXIT_UNEXPECTED", "GENERATION_KEY",
    "INTERFACE_VERSION",
    "STAGE_EXIT_CODES", "TASK_STAGE",
    "UNEXPECTED_STAGE_CODE", "Adapter", "AdapterBase", "AdapterError", "AddressSuggester",
    "AddressSuggestion", "Aligner", "AsrResult", "Capabilities", "Diarizer", "DurationControl",
    "ExtractResult", "Extractor", "MixClip", "MixInput", "Mixer", "PreviewRunFn", "ProgressFn",
    "Segment", "SeparationResult", "Separator", "SpeakerTurn", "Stage", "StageError", "StageRunFn",
    "TTSAdapter", "TTSCapabilities", "TTSRequest", "TTSResult", "TaskProgress", "TaskRunFn",
    "TranslateCapabilities", "TranslateItem", "Translator", "VoiceRef", "Word", "as_stage", "free_cuda",
    "is_oom", "stage_error",
]
