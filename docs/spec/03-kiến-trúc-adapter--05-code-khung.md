## Kiến trúc adapter

### Code khung

##### ▸ Giao diện chung (dubcore/core/interfaces.py)

```
# dubcore/types.py: hợp đồng chung cho mọi adapter (chốt ở đầu GĐ1; cả nhóm duyệt).
# Chỉ dùng thư viện chuẩn: API, orchestrator và runner import được mà không cần torch.
from __future__ import annotations

import gc
import sys
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable, ClassVar, Protocol, Sequence, runtime_checkable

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
    clone_per_line: bool = False       # voice_mode clone_per_line: mỗi câu dùng đoạn gốc của chính câu làm mẫu
    needs_ref_text: bool = False       # cần văn bản đúng của mẫu (F5-TTS)
    duration_controls: frozenset[DurationControl] = frozenset({DurationControl.NONE})
    speed_range: tuple[float, float] | None = None   # khoảng speed adapter chấp nhận
    duration_embedding: bool = False   # mức 3: chỉ checkpoint fine-tune có embedding thời lượng
    max_ref_seconds: float | None = None
    seed_deterministic: bool = True

@dataclass(frozen=True)
class TranslateCapabilities(Capabilities):
    target_languages: frozenset[str] = frozenset({"vi"})
    uses_context: bool = False         # dịch theo lô, có câu trước và sau
    respects_max_chars: bool = False   # làm theo vi_max_chars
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
# stage_error("synthesize", AdapterError("REF_TEXT_REQUIRED")) -> TTS_FAILED, mã 15, details.adapter_code giữ mã gốc;
# LANGUAGE_NOT_SUPPORTED ở asr -> mã 13, ở tts -> TTS_FAILED; KeyError ở separate -> STAGE_FAILED (đề xuất), mã 1;
# wrap_load đổi RuntimeError "size mismatch" thành MODEL_LOAD_FAILED và để OOM lọt ra nguyên lớp.
```

##### ▸ Registry (dubcore/core/registry.py)

```
# dubcore/registry.py: đăng ký adapter, nạp cấu hình, gộp profile/preset/tuỳ chọn job/
# oom_fallback, dựng lệnh tiến trình con theo venv của adapter và mô tả adapter cho
# GET /system/capabilities (canon mục 19).
from __future__ import annotations

import copy
import importlib
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence, TypeVar

from dubcore.types import TASK_STAGE, Adapter, AdapterError, Stage, as_stage

C = TypeVar("C", bound=type)

@dataclass(frozen=True)
class AdapterSpec:
    stage: Stage
    name: str
    cls: type
    venv: str                          # khoá trong mục envs của YAML
    requires_env: tuple[str, ...] = ()

_REGISTRY: dict[tuple[Stage, str], AdapterSpec] = {}

# Import lười "khâu.tên" -> module. Module adapter KHÔNG import torch ở mức module,
# nên API (venv core) đọc được capabilities mà không cần thư viện model.
MANIFEST: dict[str, str] = {
    "extract.ffmpeg_extract": "dubcore.adapters.extract.ffmpeg_extract",
    "separate.demucs": "dubcore.adapters.separate.demucs",
    "asr.faster_whisper": "dubcore.adapters.asr.faster_whisper",
    "align.whisperx_align": "dubcore.adapters.asr.whisperx_align",
    "diarize.pyannote": "dubcore.adapters.diarize.pyannote",
    "diarize.single_speaker": "dubcore.adapters.diarize.single_speaker",
    "translate.qwen25_hf": "dubcore.adapters.translate.qwen25_hf",
    "translate.qwen25_gguf": "dubcore.adapters.translate.qwen25_gguf",
    "translate.nllb200": "dubcore.adapters.translate.nllb200",
    "tts.indextts2_vi": "dubcore.adapters.tts.indextts",
    "tts.indextts25_base": "dubcore.adapters.tts.indextts",
    "tts.indextts25_vi": "dubcore.adapters.tts.indextts",
    "tts.f5tts_vi": "dubcore.adapters.tts.f5tts_vi",
    "tts.vixtts": "dubcore.adapters.tts.vixtts",
    "tts.mms_tts_vie": "dubcore.adapters.tts.mms_tts_vie",
    "mix.ffmpeg_mix": "dubcore.adapters.mix.ffmpeg_mix",
}

# Khâu mà job tự chọn adapter qua options (canon mục 19). Giá trị là tên preset; preset mặc định
# của một adapter trùng tên adapter. Các khâu khác chọn bằng cấu hình máy chủ, không lộ ra web.
JOB_OPTION_ADAPTER: dict[Stage, tuple[str, str]] = {
    Stage.TTS: ("tts", "adapter"),
    Stage.TRANSLATE: ("translation", "adapter"),
}
_SEG_ID = re.compile(r"seg_\d{5}")

def register(stage: Stage | str, name: str, *, venv: str,
             requires_env: tuple[str, ...] = ()) -> Callable[[C], C]:
    st = as_stage(stage)

    def deco(cls: C) -> C:
        old = _REGISTRY.get((st, name))
        if old is not None and old.cls.__qualname__ != cls.__qualname__:
            raise ValueError(f"trùng tên adapter {st.value}.{name}")
        cls.name = name   # type: ignore[attr-defined]
        cls.stage = st    # type: ignore[attr-defined]
        _REGISTRY[(st, name)] = AdapterSpec(st, name, cls, venv, requires_env)
        return cls

    return deco

def get_spec(stage: Stage | str, name: str, module: str | None = None) -> AdapterSpec:
    st = as_stage(stage)
    key = (st, name)
    if key not in _REGISTRY:
        mod = module or MANIFEST.get(f"{st.value}.{name}")
        if mod is None:
            raise AdapterError("ADAPTER_NOT_FOUND", f"{st.value}.{name}")
        try:
            importlib.import_module(mod)  # decorator chạy khi import
        except ImportError as e:
            raise AdapterError("ADAPTER_NOT_FOUND", f"{mod}: {e}") from e
        if key not in _REGISTRY:
            raise AdapterError("ADAPTER_NOT_FOUND", f"{mod} không đăng ký {st.value}.{name}")
    return _REGISTRY[key]

def create(stage: Stage | str, name: str, params: Mapping[str, Any] | None = None,
           module: str | None = None) -> Adapter:
    """Tạo adapter, CHƯA nạp model. load() gọi trong tiến trình con của đúng venv."""
    spec = get_spec(stage, name, module)
    missing = [k for k in spec.requires_env if not os.environ.get(k)]
    if missing:
        raise AdapterError("MODEL_LOAD_FAILED", "thiếu biến môi trường", missing=missing)
    try:
        return spec.cls(**dict(params or {}))
    except TypeError as e:  # sai tên tham số trong YAML
        raise AdapterError("INVALID_ADAPTER_PARAMS", f"{spec.stage.value}.{name}: {e}") from e

def create_from_config(stage: Stage | str, stage_cfg: Mapping[str, Any]) -> Adapter:
    return create(stage, stage_cfg["adapter"], stage_cfg.get("params"), stage_cfg.get("module"))

def list_specs(stage: Stage | str | None = None) -> list[AdapterSpec]:
    """Mọi adapter khai báo trong MANIFEST (cho selfcheck và trang benchmark)."""
    for mod in sorted(set(MANIFEST.values())):
        try:
            importlib.import_module(mod)
        except ImportError:
            continue  # selfcheck của venv sẽ báo lỗi cụ thể
    st = as_stage(stage) if stage is not None else None
    return [s for s in _REGISTRY.values() if st is None or s.stage is st]

def deep_merge(base: Mapping[str, Any], over: Mapping[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(dict(base))
    for k, v in over.items():
        if isinstance(v, Mapping) and isinstance(out.get(k), Mapping):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out

def override_stage(st: Mapping[str, Any], over: Mapping[str, Any]) -> dict[str, Any]:
    """Đổi sang adapter khác thì bỏ params cũ, tránh truyền nhầm tham số giữa hai model."""
    if "adapter" in over and over["adapter"] != st.get("adapter"):
        st = {k: v for k, v in st.items() if k not in ("params", "oom_fallback")}
    return deep_merge(st, over)

def load_config(path: str | Path) -> dict[str, Any]:
    """Đọc pipeline.yaml rồi gộp các file trong includes (cùng thư mục; file chưa có thì bỏ qua)."""
    import yaml  # pyyaml là phụ thuộc của lõi

    path = Path(path)
    cfg = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    for inc in cfg.pop("includes", None) or []:
        p = path.parent / inc
        if p.exists():
            cfg = deep_merge(cfg, yaml.safe_load(p.read_text(encoding="utf-8")) or {})
    return cfg

def resolve_stage(cfg: Mapping[str, Any], stage: Stage | str, profile: str, oom_level: int = 0,
                  preset: str | None = None,
                  job_options: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Cấu hình cuối = gốc -> profile -> preset (tham số CLI, hoặc options.tts.adapter /
    options.translation.adapter của job) -> chế độ tắt (diarize.enabled=false) -> oom_fallback."""
    st_enum = as_stage(stage)
    key = st_enum.value
    if key not in cfg.get("stages", {}):
        raise AdapterError("INVALID_ADAPTER_PARAMS", f"cấu hình thiếu stages.{key}")
    if profile not in cfg.get("profiles", {}):
        raise AdapterError("INVALID_ADAPTER_PARAMS", f"không có profile {profile}")
    base = cfg["stages"][key]
    st = copy.deepcopy(dict(base))
    prof = (cfg["profiles"][profile] or {}).get("stages", {}).get(key)
    if prof:
        st = override_stage(st, prof)
    if preset is None and job_options and st_enum in JOB_OPTION_ADAPTER:
        group, field_name = JOB_OPTION_ADAPTER[st_enum]
        preset = (job_options.get(group) or {}).get(field_name)
    presets = cfg.get("presets", {}).get(key, {})
    if preset is not None and not (preset == base.get("adapter") and preset not in presets):
        if preset not in presets:
            raise AdapterError("INVALID_ADAPTER_PARAMS", f"preset {preset} không có cho {key}")
        st = override_stage(st, presets[preset])
    if st_enum is Stage.DIARIZE and job_options is not None \
            and not (job_options.get("diarize") or {}).get("enabled", True):
        st = override_stage(st, st.get("disabled") or {"adapter": "single_speaker", "params": {}})
    if oom_level > 0 and "oom_fallback" in st:
        st = override_stage(st, st["oom_fallback"])
    for k in ("oom_fallback", "disabled"):
        st.pop(k, None)
    return st

def stage_command(cfg: Mapping[str, Any], name: Stage | str, job_dir: Path, profile: str,
                  oom_level: int = 0, preset: str | None = None, adapter: str | None = None,
                  segments: Sequence[str] | None = None,
                  job_options: Mapping[str, Any] | None = None) -> list[str]:
    """Lệnh tiến trình con, ví dụ envs/f5tts/bin/python -m dubcore.run tts --job-dir ...
    name là tên khâu (tts) hoặc tác vụ lẻ (synthesize, retranslate, address_suggest, shorten; canon mục 10). job_options đọc
    từ job.json; dubcore.run gọi resolve_stage với cùng job_options nên hai phía chọn cùng adapter."""
    stage = as_stage(name)
    label = name.value if isinstance(name, Stage) else name
    is_task = label in TASK_STAGE
    if is_task and not segments and label != "address_suggest":   # address_suggest chạy cả job
        raise AdapterError("INVALID_ADAPTER_PARAMS", f"{label} cần danh sách segments")
    if segments and not is_task:
        raise AdapterError("INVALID_ADAPTER_PARAMS", f"--segments chỉ dùng cho {sorted(TASK_STAGE)}")
    bad = [s for s in segments or [] if not _SEG_ID.fullmatch(s)]
    if bad:
        raise AdapterError("INVALID_ADAPTER_PARAMS", f"id câu sai dạng: {bad}")
    st = resolve_stage(cfg, stage, profile, oom_level, preset, job_options)
    spec = get_spec(stage, adapter or st["adapter"], st.get("module"))
    for sub_stage, sub in st.items():  # bước con (asr.align) phải cùng venv để chạy chung tiến trình
        if isinstance(sub, Mapping) and "adapter" in sub:
            if get_spec(sub_stage, sub["adapter"], sub.get("module")).venv != spec.venv:
                raise AdapterError("INVALID_ADAPTER_PARAMS", f"{sub_stage} khác venv với {stage.value}")
    env = cfg.get("envs", {}).get(spec.venv)
    if not env:
        raise AdapterError("INVALID_ADAPTER_PARAMS", f"mục envs thiếu venv {spec.venv}")
    cmd = [env["python"], "-m", "dubcore.run", label, "--job-dir", str(job_dir), "--profile", profile]
    if oom_level:
        cmd += ["--oom-level", str(oom_level)]
    if preset:
        cmd += ["--preset", preset]
    if adapter:
        cmd += ["--adapter", adapter]
    if segments:
        cmd += ["--segments", ",".join(segments)]
    return cmd

def venv_available(cfg: Mapping[str, Any], spec: AdapterSpec) -> bool:
    """available=false trên web khi venv của adapter chưa dựng (canon mục 19)."""
    env = cfg.get("envs", {}).get(spec.venv)
    return bool(env) and Path(env["python"]).exists()

def describe_stage(cfg: Mapping[str, Any], stage: Stage | str,
                   profile: str = "gpu12") -> list[dict[str, Any]]:
    """Mục "adapters" của GET /system/capabilities (canon mục 19): khối gốc và mọi preset của khâu.
    Chỉ dựng adapter để đọc capabilities, không load, nên chạy được trong venv core."""
    st_enum = as_stage(stage)
    names = [cfg["stages"][st_enum.value]["adapter"], *cfg.get("presets", {}).get(st_enum.value, {})]
    out: list[dict[str, Any]] = []
    for name in dict.fromkeys(names):  # bỏ trùng, giữ thứ tự
        try:
            st = resolve_stage(cfg, st_enum, profile, preset=name)
            spec = get_spec(st_enum, st["adapter"], st.get("module"))
            caps = create_from_config(st_enum, st).capabilities
        except AdapterError as e:
            out.append({"name": name, "available": False, "reason": e.code})
            continue
        item: dict[str, Any] = {"name": name, "adapter": spec.name, "languages": sorted(caps.languages),
                                "license": caps.license, "available": venv_available(cfg, spec)}
        if st_enum is Stage.TTS:
            from dubcore.duration import duration_factor_range, policy_from_options, supported_duration_modes
            budget = policy_from_options(st, {}).max_total_speedup
            item.update(clone=caps.clone, needs_ref_text=caps.needs_ref_text,
                        duration_modes=supported_duration_modes(caps),
                        duration_factor_range=list(duration_factor_range(caps, budget)))
        out.append(item)
    return out

# Đã chạy thử trong bộ nhớ (Python 3.11) với adapter giả và configs/pipeline.yaml bên dưới:
#   stage_command(cfg, "tts", Path("/data/jobs/job_7k2m9qxa"), "gpu12", 1, "f5tts_vi")
#   -> ['envs/f5tts/bin/python', '-m', 'dubcore.run', 'tts', '--job-dir', '/data/jobs/job_7k2m9qxa',
#       '--profile', 'gpu12', '--oom-level', '1', '--preset', 'f5tts_vi']
#   stage_command(cfg, "synthesize", ..., segments=["seg_00012", "seg_00015"],
#                 job_options={"tts": {"adapter": "f5tts_vi"}})
#   -> ['envs/f5tts/bin/python', '-m', 'dubcore.run', 'synthesize', ..., '--segments', 'seg_00012,seg_00015']
#   diarize với options.diarize.enabled=false -> envs/core, adapter single_speaker, không đòi HF_TOKEN.
#   translate --oom-level 1 -> envs/gguf; retranslate -> envs/llm; profile cpu_debug: tts -> envs/llm (mms_tts_vie).
#   Preset lạ, profile lạ, synthesize thiếu segments, --segments cho khâu thường, id "12" -> INVALID_ADAPTER_PARAMS.
#   describe_stage(cfg, "tts"): f5tts_vi duration_factor_range [0.77, 1.43]; indextts25_vi duration_modes [1, 2, 3];
#   available=false vì máy thử chưa dựng venv.
```

##### ▸ Điều khiển thời lượng (dubcore/tts/duration.py)

```
# dubcore/audio.py: đo độ dài phần có tiếng, dùng CHUNG cho DurationController, mix và
# metric (canon mục 18: speech_span(path, top_db=40) sau khi cắt lặng đầu và cuối).
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import soundfile as sf

from dubcore.types import AdapterError

FRAME_S, HOP_S = 0.025, 0.010
SILENT_PEAK = 1e-4                  # khung to nhất dưới -80 dBFS: coi cả file là im lặng
_PAUSE = re.compile(r"[,;:.!?…]+")

def speech_bounds(wav: np.ndarray, sr: int, top_db: float = 40.0) -> tuple[int, int]:
    """(mẫu đầu, mẫu cuối) của phần có tiếng: khung có RMS không thấp hơn khung to nhất quá top_db dB."""
    x = np.asarray(wav, dtype=np.float32)
    if x.ndim > 1:
        x = x.mean(axis=1)
    frame, hop = max(1, int(sr * FRAME_S)), max(1, int(sr * HOP_S))
    if len(x) < frame:
        return 0, 0
    n = 1 + (len(x) - frame) // hop
    idx = np.arange(frame)[None, :] + hop * np.arange(n)[:, None]
    rms = np.sqrt(np.mean(x[idx] ** 2, axis=1))
    peak = float(rms.max())
    if peak < SILENT_PEAK:
        return 0, 0
    voiced = np.flatnonzero(rms >= peak * 10 ** (-top_db / 20))
    return int(voiced[0] * hop), int(voiced[-1] * hop + frame)

def speech_span(path: Path | str, top_db: float = 40.0) -> float:
    """Độ dài (giây) từ chỗ bắt đầu có tiếng tới chỗ hết tiếng."""
    wav, sr = sf.read(str(path), dtype="float32")
    start, end = speech_bounds(wav, sr, top_db)
    return (end - start) / sr

def trim_silence(path: Path | str, top_db: float = 40.0, keep_s: float = 0.05) -> float:
    """Cắt lặng đầu và cuối ngay trên file, chừa keep_s mỗi bên. Trả độ dài file mới (giây)."""
    wav, sr = sf.read(str(path), dtype="float32")
    start, end = speech_bounds(wav, sr, top_db)
    if end <= start:
        raise AdapterError("EMPTY_AUDIO", f"{path}: không có tiếng")
    keep = int(keep_s * sr)
    wav = wav[max(0, start - keep):min(len(wav), end + keep)]
    tmp = Path(path).with_suffix(".trim.wav")
    sf.write(str(tmp), wav, sr, subtype="PCM_16")
    tmp.replace(path)
    return len(wav) / sr

def estimate_speech_seconds(text: str, sec_per_syllable: float = 0.22, pause_s: float = 0.15,
                            min_s: float = 0.3) -> float:
    """Ước lượng thời lượng nói tự nhiên của câu tiếng Việt: số âm tiết × sec_per_syllable, cộng nghỉ
    ở dấu câu giữa câu. Số, ngày, ký hiệu được đọc thành chữ trước khi đếm."""
    from dubcore.text.vi_normalize import normalize_vi

    t = normalize_vi(text)
    syllables = len(re.findall(r"\w+", t))
    pauses = len(_PAUSE.findall(t.rstrip(" .!?…")))
    return max(min_s, syllables * sec_per_syllable + pauses * pause_s)

# =====================================================================================================
# dubcore/duration.py: khớp thời lượng dùng chung cho mọi adapter TTS.
# Adapter chỉ đưa "núm" (speed, total_duration, tokens); chính sách nằm ở đây.
# Bảng chọn chiến lược:
#   có duration_factor (người dùng đặt, chỉ mức 1): sinh một lần với speed = 1 / duration_factor
#   mức 1: regenerate nếu adapter có SPEED, không thì post_stretch
#   mức 2: native nếu có TOTAL_DURATION hoặc TOKENS, không thì như mức 1
#   mức 3: native kèm embedding nếu duration_embedding, không thì hạ về mức 2
#   sau mọi chiến lược (trừ none): còn dài hơn đích quá tolerance thì post_stretch
# Ngân sách chung (canon mục 18): speed × tốc độ ngầm của native × post_stretch × atempo của mix
# không vượt max_total_speedup. Vẫn dài hơn khe thì meta.too_long = True để khâu tts đặt
# flags.too_long cho khâu dịch rút gọn. Mọi độ dài đo bằng dubcore.audio.speech_span.
from __future__ import annotations

import logging
import shutil
import subprocess
from dataclasses import dataclass, replace
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Mapping

from dubcore.audio import estimate_speech_seconds, speech_span, trim_silence
from dubcore.types import AdapterError, DurationControl as DC
from dubcore.types import TTSAdapter, TTSCapabilities, TTSRequest, TTSResult

log = logging.getLogger(__name__)

class Strategy(str, Enum):
    NONE = "none"                  # sinh tự nhiên (benchmark tốc độ nói tự nhiên)
    REGENERATE = "regenerate"      # mức 1: sinh, đo, sinh lại với hệ số tốc độ
    NATIVE = "native"              # mức 2 và 3: total_duration (F5) hoặc tokens (IndexTTS)
    POST_STRETCH = "post_stretch"  # sinh tự nhiên rồi co bằng ffmpeg, dự phòng cuối

@dataclass(frozen=True)
class DurationPolicy:
    tolerance: float = 0.05          # lệch cho phép so với đích
    max_attempts: int = 2            # mức 1: tổng số lần sinh, gồm lần đầu
    min_speed: float = 1.0           # tự động không làm chậm (canon mục 8); duration_factor thủ công bỏ sàn này
    max_speed: float = 1.3
    max_total_speedup: float = 1.3   # ngân sách chung tts + mix (canon mục 18)
    sec_per_syllable: float = 0.22   # ước lượng tốc độ nói tự nhiên; hiệu chỉnh theo preset trong GĐ1 (chiến lược none)
    top_db: float = 40.0             # ngưỡng của speech_span (canon mục 18)
    stretch_engine: str = "atempo"   # atempo | rubberband
    fallback_post_stretch: bool = True

    def __post_init__(self) -> None:
        if not (self.max_total_speedup >= 1.0 and self.max_attempts >= 1 and self.tolerance >= 0
                and 0 < self.min_speed <= self.max_speed and self.sec_per_syllable > 0):
            raise AdapterError("INVALID_ADAPTER_PARAMS", f"tts.duration không hợp lệ: {self}")

def policy_from_options(stage_cfg: Mapping[str, Any], job_options: Mapping[str, Any]) -> DurationPolicy:
    d = dict(stage_cfg.get("duration") or {})
    budget = float(d.get("max_total_speedup", 1.3))
    user = (job_options.get("mix") or {}).get("max_atempo")
    if user is not None:
        budget = min(budget, float(user))  # options.mix.max_atempo chỉ siết ngân sách, không nới
    d["max_total_speedup"] = max(1.0, budget)
    try:
        return DurationPolicy(**d)
    except TypeError as e:  # khoá lạ trong khối duration của YAML
        raise AdapterError("INVALID_ADAPTER_PARAMS", f"tts.duration: {e}") from e

def supported_duration_modes(caps: TTSCapabilities) -> list[int]:
    """Cho GET /system/capabilities. Mức 1 và 2 luôn chạy được nhờ post_stretch dự phòng."""
    modes = [1, 2]
    if caps.duration_embedding and DC.TOKENS in caps.duration_controls:
        modes.append(3)
    return modes

def duration_factor_range(caps: TTSCapabilities, max_total_speedup: float = 1.3) -> tuple[float, float]:
    """duration_factor_range theo adapter (canon mục 18, 19); speed = 1 / duration_factor. Adapter không
    có SPEED thì áp bằng atempo (0,5 đến 2,0). Phía nhanh luôn bị chặn bởi ngân sách tăng tốc."""
    lo, hi = 0.5, 2.0
    if DC.SPEED in caps.duration_controls and caps.speed_range is not None:
        lo, hi = caps.speed_range
    lo, hi = max(lo, 0.5), min(hi, 2.0, max_total_speedup)
    return round(1.0 / hi, 2), round(1.0 / lo, 2)

class Stretcher:
    """Co giãn giữ cao độ bằng ffmpeg. rubberband cần ffmpeg build với --enable-librubberband."""

    def __init__(self, engine: str = "atempo", ffmpeg: str = "ffmpeg") -> None:
        self.ffmpeg = ffmpeg
        self.engine = engine
        if engine == "rubberband" and not self._has_filter("rubberband"):
            log.warning("ffmpeg không có filter rubberband, chuyển sang atempo")
            self.engine = "atempo"

    def _has_filter(self, name: str) -> bool:
        out = subprocess.run([self.ffmpeg, "-hide_banner", "-filters"],
                             capture_output=True, text=True, check=False).stdout
        for line in out.splitlines():
            parts = line.split()
            if len(parts) > 1 and parts[1] == name:
                return True
        return False

    def stretch(self, src: Path, dst: Path, tempo: float) -> None:
        # atempo nhận [0.5, 100]; trên 2.0 sẽ bỏ mẫu. Ở đây 0.5 <= tempo <= max_total_speedup.
        flt = f"rubberband=tempo={tempo:.4f}" if self.engine == "rubberband" else f"atempo={tempo:.4f}"
        tmp = dst.with_name(dst.stem + ".stretch.wav")
        proc = subprocess.run([self.ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                               "-i", str(src), "-filter:a", flt, str(tmp)],
                              capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise AdapterError("FFMPEG_FAILED", proc.stderr[-400:])
        tmp.replace(dst)

class DurationController:
    def __init__(self, adapter: TTSAdapter, policy: DurationPolicy | None = None,
                 stretcher: Stretcher | None = None,
                 measure: Callable[[Path], float] | None = None,
                 trim: Callable[[Path], object] | None = None,
                 estimate: Callable[[str], float] | None = None) -> None:
        self.adapter = adapter
        self.caps = adapter.capabilities
        self.policy = p = policy or DurationPolicy()
        self.stretcher = stretcher or Stretcher(p.stretch_engine)
        self.measure = measure or (lambda path: speech_span(path, p.top_db))
        self.trim = trim or (lambda path: trim_silence(path, p.top_db))
        self.estimate = estimate or (lambda text: estimate_speech_seconds(text, p.sec_per_syllable))

    def choose(self, duration_mode: int, override: Strategy | None = None) -> Strategy:
        ctl = self.caps.duration_controls
        has_native = bool(ctl & {DC.TOTAL_DURATION, DC.TOKENS})
        if override is not None:
            if override is Strategy.REGENERATE and DC.SPEED not in ctl:
                raise AdapterError("DURATION_STRATEGY_UNSUPPORTED", f"{self.adapter.name}: không có speed")
            if override is Strategy.NATIVE and not has_native:
                raise AdapterError("DURATION_STRATEGY_UNSUPPORTED", f"{self.adapter.name}: không tự khớp")
            return override
        if duration_mode == 3:
            if self.caps.duration_embedding:
                return Strategy.NATIVE
            log.warning("%s không có mức 3, hạ về mức 2", self.adapter.name)
            duration_mode = 2
        if duration_mode == 2 and has_native:
            return Strategy.NATIVE
        if DC.SPEED in ctl:
            return Strategy.REGENERATE
        return Strategy.POST_STRETCH

    def synthesize(self, req: TTSRequest, target: float, duration_mode: int = 2,
                   override: Strategy | None = None, duration_factor: float | None = None) -> TTSResult:
        if target <= 0:
            raise AdapterError("INVALID_TARGET_DURATION", f"target={target}")
        if duration_factor is not None:  # người dùng đặt (chỉ mức 1, canon mục 5 và 18)
            strategy = Strategy.REGENERATE if DC.SPEED in self.caps.duration_controls else Strategy.POST_STRETCH
            res = self._manual(req, duration_factor)
        else:
            strategy = self.choose(duration_mode, override)
            if strategy is Strategy.REGENERATE:
                res = self._regenerate(req, target)
            elif strategy is Strategy.NATIVE:
                res = self._native(req, target, duration_mode == 3 and self.caps.duration_embedding)
            else:
                res = self._gen(req, DC.NONE)
            if strategy is Strategy.POST_STRETCH or (
                    strategy is not Strategy.NONE and self.policy.fallback_post_stretch):
                res = self._post_stretch(res, target)
        res.strategy = strategy.value
        res.target_duration = target
        res.meta["fit_error"] = round(res.duration / target - 1.0, 4)
        res.meta["total_speedup"] = round(self._pre_speedup(res) * res.meta.get("stretch", 1.0), 4)
        res.meta["too_long"] = res.duration > target * (1.0 + self.policy.tolerance)
        return res

    def _gen(self, req: TTSRequest, control: DC, **changes: Any) -> TTSResult:
        res = self.adapter.synthesize(replace(req, control=control, **changes))
        self.trim(res.wav_path)                    # cắt lặng đầu cuối, chừa 50 ms (canon mục 18)
        res.duration = self.measure(res.wav_path)  # luôn đo lại từ file, không tin số adapter báo
        return res

    @staticmethod
    def _pre_speedup(res: TTSResult) -> float:
        """Phần tăng tốc trước post_stretch: speed của núm SPEED nhân tốc độ ngầm của native."""
        speed = res.speed if res.control is DC.SPEED else 1.0
        return speed * float(res.meta.get("implied_speed", 1.0))

    def _speed_bounds(self) -> tuple[float, float]:
        lo = self.policy.min_speed
        hi = min(self.policy.max_speed, self.policy.max_total_speedup)
        if self.caps.speed_range is not None:
            lo, hi = max(lo, self.caps.speed_range[0]), min(hi, self.caps.speed_range[1])
        return lo, max(lo, hi)

    def _manual(self, req: TTSRequest, duration_factor: float) -> TTSResult:
        """speed = 1 / duration_factor, kẹp theo capabilities và ngân sách. Bỏ min_speed vì đây là
        lựa chọn có chủ ý của người dùng. Sinh một lần, không kéo về khe."""
        if not 0.5 <= duration_factor <= 2.0:
            raise AdapterError("INVALID_DURATION_FACTOR", f"duration_factor={duration_factor}")
        has_speed = DC.SPEED in self.caps.duration_controls
        lo, hi = 0.5, 2.0
        if has_speed and self.caps.speed_range is not None:
            lo, hi = self.caps.speed_range
        speed = min(max(1.0 / duration_factor, lo), hi, self.policy.max_total_speedup)
        if has_speed:
            res = self._gen(req, DC.SPEED, speed=speed)
        else:
            res = self._gen(req, DC.NONE)
            if abs(speed - 1.0) > 1e-3:
                self._stretch(res, speed)
        res.meta["duration_factor"] = duration_factor
        return res

    def _regenerate(self, req: TTSRequest, target: float) -> TTSResult:
        lo, hi = self._speed_bounds()
        tmp_dir = req.out_path.parent / "tmp"  # tts/tmp/ theo canon mục 2
        tmp_dir.mkdir(parents=True, exist_ok=True)
        tries: list[TTSResult] = []
        speed = min(max(1.0, lo), hi)
        for attempt in range(1, self.policy.max_attempts + 1):
            out = req.out_path if attempt == 1 else tmp_dir / f"{req.out_path.stem}.try{attempt}.wav"
            res = self._gen(req, DC.SPEED, speed=speed, out_path=out)
            tries.append(res)
            ratio = res.duration / target
            if abs(ratio - 1.0) <= self.policy.tolerance:
                break
            new_speed = min(hi, max(lo, speed * ratio))  # thời lượng tỉ lệ nghịch với tốc độ
            if abs(new_speed - speed) < 1e-3:
                break  # chạm trần hoặc sàn: sinh lại vô ích
            speed = new_speed
        best = min(tries, key=lambda r: abs(r.duration - target))
        best.attempts = len(tries)
        if best.wav_path != req.out_path:
            shutil.move(str(best.wav_path), str(req.out_path))
            best.wav_path = req.out_path
        for r in tries:
            if r is not best and r.wav_path != req.out_path:
                r.wav_path.unlink(missing_ok=True)
        return best

    def _native(self, req: TTSRequest, target: float, embedding: bool) -> TTSResult:
        # Đích của núm: câu tự nhiên ngắn hơn khe thì giữ tốc độ tự nhiên (mix đệm lặng, canon mục 8);
        # dài hơn khe thì nén, nhưng tốc độ ngầm không vượt ngân sách. Phần dư còn lại: post_stretch
        # trong phần ngân sách còn lại, rồi cờ too_long.
        natural = self.estimate(req.text)
        if natural <= target:
            native_target = natural
        else:
            native_target = max(target, natural / self.policy.max_total_speedup)
        ctl = self.caps.duration_controls
        control = DC.TOTAL_DURATION if DC.TOTAL_DURATION in ctl else DC.TOKENS
        res = self._gen(req, control, target_duration=native_target, use_duration_embedding=embedding)
        res.meta["native_target"] = round(native_target, 3)
        res.meta["implied_speed"] = round(max(1.0, natural / native_target), 4)  # ước lượng, tính vào ngân sách
        return res

    def _post_stretch(self, res: TTSResult, target: float) -> TTSResult:
        ratio = res.duration / target
        if ratio <= 1.0 + self.policy.tolerance:
            return res  # vừa hoặc ngắn hơn khe: mix đệm lặng, không làm chậm
        room = self.policy.max_total_speedup / max(1.0, self._pre_speedup(res))
        tempo = min(ratio, room)
        if tempo > 1.0 + 1e-3:
            self._stretch(res, tempo)
        return res

    def _stretch(self, res: TTSResult, tempo: float) -> None:
        self.stretcher.stretch(res.wav_path, res.wav_path, tempo)
        self.trim(res.wav_path)
        res.duration = self.measure(res.wav_path)
        res.meta["stretch"] = round(tempo, 4)

# Dùng trong dubcore/stages/tts.py (run(job_dir, cfg, progress); stage_cfg = resolve_stage(..., job_options)):
#   adapter = registry.create_from_config("tts", stage_cfg); adapter.load()
#   ctrl = DurationController(adapter, policy_from_options(stage_cfg, job["options"]))
#   res = ctrl.synthesize(
#       TTSRequest(text=seg["vi"], out_path=job_dir / "tts" / f"{seg['id']}.wav",
#                  ref=voice_ref_for(job, seg), seed=stage_cfg.get("seed")),
#       # voice_ref_for: voice_mode clone -> refs/SPK_n.wav; clone_per_line (cần capabilities.clone_per_line)
#       # -> đoạn gốc của chính câu, text = seg["text"]; câu quá ngắn hoặc ồn thì lùi về refs/SPK_n.wav.
#       target=seg["end"] - seg["start"], duration_mode=job["options"]["tts"]["duration_mode"],
#       duration_factor=task_params.get("duration_factor"))   # chỉ tác vụ synthesize ở mức 1
#   seg["tts"] nhận: duration, target_duration, duration_mode, speed, adapter (tên preset), strategy,
#   total_speedup, stretch; seg["flags"]["too_long"] = res.meta["too_long"]. Tên preset TTS của lần chạy
#   ghi vào job.json để output và job_metrics mang tts_adapter (canon mục 19).
#   Mix: MixClip(pre_speedup=seg["tts"]["total_speedup"]); atempo = min(max_total_speedup / max(1, pre_speedup),
#   max(1, duration / target)); ghi seg["tts"]["mix_atempo"] để metric đọc đúng hệ số đã áp.
#
# Đã chạy thử trong bộ nhớ (Python 3.11) với adapter giả, hàm đo giả và Stretcher giả:
#   mức 1, câu 3,0 s vào khe 2,7 s: 2 lần sinh, speed 1,111, total_speedup 1,111;
#   câu 5,0 s vào khe 2,7 s: speed chạm 1,3, không post_stretch thêm, total_speedup 1,3, too_long=True;
#   câu 2,0 s vào khe 2,7 s: 1 lần sinh, speed 1,0 (không làm chậm);
#   native với ước lượng 3,5 / 5,0 / 2,0 s và khe 2,7 s: đích của núm 2,7 / 3,846 / 2,0 s, total_speedup <= 1,3;
#   duration_factor 1,25 -> speed 0,8; 0,5 -> speed 1,3 (kẹp ngân sách); 3,0 -> INVALID_DURATION_FACTOR;
#   khoá lạ trong khối duration -> INVALID_ADAPTER_PARAMS; options.mix.max_atempo 1,2 siết ngân sách về 1,2;
#   3.000 tổ hợp ngẫu nhiên (adapter, mức, độ dài, khe, sai số ước lượng): total_speedup không vượt 1,3.
#   speech_span và trim_silence chưa chạy thử (máy thử không có numpy); kiểm ở tests/unit/test_audio.py.
```

##### ▸ Adapter mẫu F5-TTS tiếng Việt

```
# dubcore/adapters/tts/f5tts_vi.py. Chạy trong venv "f5tts" (requirements/f5tts.in ghim f5-tts==1.1.22).
# API đọc ngày 07/10/2026 trong wheel f5_tts-1.1.22 trên PyPI (trùng nhánh main), file
# f5_tts/infer/utils_infer.py và f5_tts/model/utils.py:
#   load_vocoder(vocoder_name="vocos", is_local=False, local_path="", device=..., hf_cache_dir=None)
#       is_local=True đọc {local_path}/config.yaml và {local_path}/pytorch_model.bin, không tải từ HF
#   load_model(model_cls, model_cfg, ckpt_path, mel_spec_type="vocos", vocab_file="", ode_method="euler",
#              use_ema=True, device=...); hàm này print ra stdout, dubcore.run đã chuyển stdout sang stderr
#   preprocess_ref_audio_text(ref_audio_orig, ref_text, show_info=print) -> (wav tạm, ref_text)
#       cắt mẫu về tối đa khoảng 12 s, thêm 50 ms lặng; ref_text rỗng thì TỰ chạy Whisper (ta cấm)
#   infer_process(ref_audio, ref_text, gen_text, model_obj, vocoder, mel_spec_type, show_info, progress,
#                 target_rms=0.1, cross_fade_duration=0.15, nfe_step=32, cfg_strength=2.0,
#                 sway_sampling_coef=-1.0, speed=1.0, fix_duration=None, device) -> (wave, 24000, spectrogram)
#   dòng 404-405: max_chars = byte(ref_text) / ref_sec × (22 - ref_sec) × speed, rồi chunk_text
#   dòng 477-487: fix_duration là TỔNG mẫu + câu sinh; câu nhiều đoạn được chia theo byte và ĐÃ cộng bù
#       cross_fade × (n - 1), nên adapter không cộng bù thêm; sai số còn lại do làm tròn khung 256 mẫu
#   dòng 491-492: câu dưới 10 byte mà fix_duration=None thì speed bị ép 0.3 (adapter tự tránh nhánh này)
#   model/utils.py: seed_everything (dòng 19); ký tự ngoài vocab map về chỉ số 0 (dòng 104);
#       convert_char_to_pinyin trả list ký tự, chữ Hán thành âm tiết pinyin (dòng 148-185)
# Model card hynt/F5-TTS-Vietnamese-ViVoice: văn bản huấn luyện "Normalize to lowercase format", giữ dấu câu.
from __future__ import annotations

import logging
import unicodedata
from typing import Any

from dubcore.audio import estimate_speech_seconds
from dubcore.registry import register
from dubcore.types import AdapterBase, AdapterError, DurationControl as DC
from dubcore.types import Stage, TTSCapabilities, TTSRequest, TTSResult, free_cuda

log = logging.getLogger(__name__)
SHORT_TEXT_BYTES = 10          # ngưỡng của F5 (utils_infer.py dòng 491)

def _quiet(*_args: Any, **_kwargs: Any) -> None:
    """Thay cho show_info=print của F5-TTS."""

@register(Stage.TTS, "f5tts_vi", venv="f5tts")
class F5TTSVi(AdapterBase):
    """F5-TTS tiếng Việt. Mặc định checkpoint hynt/F5-TTS-Vietnamese-ViVoice (kiến trúc F5TTS_Base)."""

    def __init__(self, ckpt_file: str, vocab_file: str, vocoder_local_path: str,
                 model_cfg: str = "F5TTS_Base", vocoder_name: str = "vocos",
                 nfe_step: int = 32, cfg_strength: float = 2.0, sway_sampling_coef: float = -1.0,
                 cross_fade_duration: float = 0.15, target_rms: float = 0.1, device: str = "cuda",
                 normalize_text: bool = True, lowercase: bool = True,
                 sec_per_syllable: float = 0.22) -> None:
        self.ckpt_file = ckpt_file
        self.vocab_file = vocab_file                  # repo hynt: danh sách ký tự nằm trong file config.json
        self.vocoder_local_path = vocoder_local_path  # thư mục cục bộ của charactr/vocos-mel-24khz
        self.model_cfg = model_cfg
        self.vocoder_name = vocoder_name
        self.nfe_step = nfe_step                      # 32 mặc định; 16 nhanh hơn, chất lượng giảm
        self.cfg_strength = cfg_strength
        self.sway_sampling_coef = sway_sampling_coef
        self.cross_fade_duration = cross_fade_duration
        self.target_rms = target_rms
        self.device = device
        self.normalize_text = normalize_text
        self.lowercase = lowercase                    # model card: 'Normalize to lowercase format'
        self.sec_per_syllable = sec_per_syllable      # chỉ cho câu dưới 10 byte; nên bằng duration.sec_per_syllable
        self.capabilities = TTSCapabilities(
            languages=frozenset({"vi"}),
            sample_rate=24_000,
            vram_gb=4.0,                              # ước tính, chưa đo
            needs_gpu=True,
            license="code MIT; checkpoint hynt CC-BY-NC-SA-4.0",
            clone=True,
            clone_per_line=True,                      # ref_text = lời gốc của chính câu
            needs_ref_text=True,
            duration_controls=frozenset({DC.NONE, DC.SPEED, DC.TOTAL_DURATION}),
            speed_range=(0.7, 1.5),                   # giới hạn tự đặt, F5 không chặn
            max_ref_seconds=12.0,
            notes=("fix_duration = mẫu + câu sinh, adapter tự cộng thời lượng mẫu. ref_text và văn bản sinh "
                   "chuẩn hoá giống nhau: NFC, chữ thường; normalize_vi chỉ cho phần tiếng Việt. Câu dưới "
                   "10 byte tự đặt fix_duration theo ước lượng âm tiết để tránh speed 0.3 của F5."),
        )
        self._model: Any = None
        self._vocoder: Any = None
        self._vocab: set[str] = set()

    def load(self) -> None:
        if self._model is None:
            self.wrap_load(self._load)  # lỗi nạp -> MODEL_LOAD_FAILED; OOM để dubcore.run đổi mã 10

    def _load(self) -> None:
        from importlib.resources import files

        from f5_tts.infer.utils_infer import load_model, load_vocoder
        from hydra.utils import get_class
        from omegaconf import OmegaConf

        cfg = OmegaConf.load(str(files("f5_tts").joinpath(f"configs/{self.model_cfg}.yaml")))
        model_cls = get_class(f"f5_tts.model.{cfg.model.backbone}")
        with open(self.vocab_file, encoding="utf-8") as f:  # đọc giống get_tokenizer(..., "custom")
            self._vocab = {line[:-1] if line.endswith("\n") else line for line in f}
        self._vocoder = load_vocoder(vocoder_name=self.vocoder_name, is_local=True,
                                     local_path=self.vocoder_local_path, device=self.device)
        self._model = load_model(model_cls, cfg.model.arch, self.ckpt_file,
                                 mel_spec_type=self.vocoder_name, vocab_file=self.vocab_file,
                                 device=self.device)

    def unload(self) -> None:
        self._model = None
        self._vocoder = None
        free_cuda()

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

        import numpy as np
        import soundfile as sf
        from f5_tts.infer.utils_infer import chunk_text, infer_process, preprocess_ref_audio_text
        from f5_tts.model.utils import convert_char_to_pinyin, seed_everything

        if req.seed is not None:
            seed_everything(req.seed)
        gen_text = self._prep_text(req.text, req.lang)
        ref_audio, ref_text = preprocess_ref_audio_text(
            str(req.ref.wav_path), self._prep_text(req.ref.text, req.ref.lang), show_info=_quiet)
        ref_sec = float(sf.info(ref_audio).duration)  # mẫu SAU khi F5 cắt và thêm 50 ms lặng

        speed, fix_duration, short_fix = 1.0, None, False
        if req.control is DC.SPEED:
            speed = req.speed
        if req.control is DC.TOTAL_DURATION:
            if req.target_duration is None or req.target_duration <= 0:
                raise AdapterError("INVALID_TARGET_DURATION", str(req.target_duration))
            fix_duration = ref_sec + req.target_duration  # F5 cắt phần mẫu ra khỏi kết quả
        elif len(gen_text.encode("utf-8")) < SHORT_TEXT_BYTES:
            # Tránh nhánh speed 0.3 của F5 (câu như "ừ."): tự đặt tổng thời lượng theo ước lượng âm tiết.
            fix_duration = ref_sec + estimate_speech_seconds(gen_text, self.sec_per_syllable) / speed
            short_fix = True

        # Chép công thức chia đoạn của infer_process (dòng 404-405) để ghi số đoạn vào meta.
        max_chars = int(len(ref_text.encode("utf-8")) / ref_sec * (22 - ref_sec) * speed)
        n_chunks = len(chunk_text(gen_text, max_chars=max_chars))
        ref_tokens = convert_char_to_pinyin([ref_text])[0]  # chữ Hán -> pinyin như lúc F5 mã hoá
        oov = sum(1 for t in ref_tokens if t not in self._vocab) / max(1, len(ref_tokens))

        wav, sr, _ = infer_process(
            ref_audio, ref_text, gen_text, self._model, self._vocoder,
            mel_spec_type=self.vocoder_name, show_info=_quiet, progress=None,
            target_rms=self.target_rms, cross_fade_duration=self.cross_fade_duration,
            nfe_step=self.nfe_step, cfg_strength=self.cfg_strength,
            sway_sampling_coef=self.sway_sampling_coef, speed=speed,
            fix_duration=fix_duration, device=self.device)
        if wav is None or len(wav) == 0:
            raise AdapterError("EMPTY_AUDIO", req.text[:60])

        wav = np.clip(np.asarray(wav, dtype=np.float32), -1.0, 1.0)
        req.out_path.parent.mkdir(parents=True, exist_ok=True)
        sf.write(str(req.out_path), wav, sr, subtype="PCM_16")
        return TTSResult(
            wav_path=req.out_path, duration=len(wav) / sr, sample_rate=int(sr), control=req.control,
            speed=speed, target_duration=req.target_duration, seed=req.seed,
            meta={"adapter": self.name, "ref_seconds": round(ref_sec, 3), "fix_duration": fix_duration,
                  "short_text_fix": short_fix, "n_chunks": n_chunks, "ref_oov_ratio": round(oov, 4),
                  "nfe_step": self.nfe_step, "ref_lang": req.ref.lang,
                  "cross_lingual": req.ref.lang != req.lang})

    def _prep_text(self, text: str, lang: str) -> str:
        """Một cách chuẩn hoá cho cả ref_text và văn bản sinh (model card: chữ thường, giữ dấu câu)."""
        text = unicodedata.normalize("NFC", text).strip()
        if self.normalize_text and lang == "vi":
            from dubcore.text.vi_normalize import normalize_vi  # số, ngày, ký hiệu -> chữ
            text = normalize_vi(text)
        return text.lower() if self.lowercase else text

# Ví dụ: mẫu refs/SPK_0.wav tiếng Anh, ref_text lấy từ words WhisperX; giả sử sau khi F5 xử lý mẫu dài 7,05 s;
# khe 2,68 s:
#   req = TTSRequest(text="Tôi chưa từng nói cô ấy lấy tiền của tôi.", out_path=job_dir/"tts"/"12.wav",
#                    ref=VoiceRef(job_dir/"refs"/"SPK_0.wav", text="I never said she stole my money", lang="en"),
#                    control=DurationControl.TOTAL_DURATION, target_duration=2.68, seed=1234)
#   -> ref_text "i never said she stole my money. ", gen_text "tôi chưa từng nói cô ấy lấy tiền của tôi.",
#      infer_process(..., fix_duration=9.73); meta.cross_lingual=True, meta.n_chunks=1.
#   Qua DurationController ở mức 2: ước lượng tự nhiên 10 âm tiết × 0,22 = 2,2 s < 2,68 s, nên đích của núm
#   là 2,2 s (không làm chậm), fix_duration = 9,25 và mix đệm khoảng 0,48 s lặng.
#   Câu "Ừ." (4 byte) với control NONE: fix_duration = 7,05 + 0,3 = 7,35 thay vì để F5 ép speed 0.3.
# Đã chạy thử trong bộ nhớ với f5_tts, hydra, omegaconf giả lập (không có GPU): đúng đường dẫn
# configs/F5TTS_Base.yaml, load_vocoder(is_local=True, local_path=...), fix_duration = mẫu + đích (9,73),
# "ừ." ra 7,35 (SPEED 1,25 ra 7,29), ref_text và văn bản sinh đều chữ thường, normalize_vi không áp cho
# ref_text tiếng Anh, RuntimeError size mismatch và ImportError lúc nạp ra MODEL_LOAD_FAILED, OOM lọt ra
# nguyên lớp, thiếu ref_text báo REF_TEXT_REQUIRED, control TOKENS báo DURATION_CONTROL_UNSUPPORTED,
# target_duration rỗng báo INVALID_TARGET_DURATION.
```

##### ▸ File cấu hình pipeline (configs/pipeline.yaml)

```
# configs/pipeline.yaml: đổi model = đổi "adapter" + "params" (hoặc --preset), không sửa code khâu.
# Mọi model là đường dẫn cục bộ dưới /data/models (canon mục 18). scripts/fetch_models.py tải trước và
# ghi repo HF, revision, sha256 vào configs/models.lock.yaml. Lúc chạy đặt HF_HUB_OFFLINE=1.
version: 1
interface_version: "1.0"
models_dir: /data/models
includes: [presets.ckpt.yaml]          # preset checkpoint indextts25_vi_s<step> do scripts/register_ckpt.py sinh (GĐ2)

envs:                                  # venv dựng bằng scripts/make_env.sh (uv), không commit
  core:     {python: envs/core/bin/python}      # API, orchestrator, runner, extract, mix, single_speaker
  demucs:   {python: envs/demucs/bin/python}
  speech:   {python: envs/speech/bin/python}    # faster-whisper + whisperx + pyannote.audio 4
  llm:      {python: envs/llm/bin/python}       # transformers + bitsandbytes; nllb200; mms_tts_vie
  gguf:     {python: envs/gguf/bin/python}      # llama-cpp-python build CUDA
  f5tts:    {python: envs/f5tts/bin/python}     # f5-tts==1.1.22 (canon mục 18)
  indextts: {python: envs/indextts/bin/python}  # uv sync từ third_party/index-tts (2.0 và 2.5)
  xtts:     {python: envs/xtts/bin/python}      # fork thinhlpg/TTS tag 0.1.1, Python 3.10

# timeout_s là đề xuất, chỉnh sau khi đo thời gian thật trong GĐ1. Quá hạn thì runner kill và ghi STAGE_TIMEOUT.
stages:
  extract:
    adapter: ffmpeg_extract
    params: {asr_sr: 16000, sep_sr: 44100, thumbnail_at: 0.1}
    timeout_s: 300
  separate:
    adapter: demucs
    params: {model: htdemucs_ft, repo: /data/models/demucs, two_stems: vocals, segment: 7, shifts: 1,
             device: cuda}
    oom_fallback: {params: {model: htdemucs, segment: 5}}
    timeout_s: 1800
  asr:
    adapter: faster_whisper
    params: {model: /data/models/faster-whisper-large-v3, compute_type: int8_float16, batch_size: 8,
             beam_size: 5, vad_filter: true, device: cuda}
    oom_fallback: {params: {batch_size: 4}}
    timeout_s: 1800
    align:                             # bước con: cùng venv speech, nạp sau khi giải phóng whisper
      adapter: whisperx_align
      params: {model_name: null, model_dir: /data/models/whisperx_align, model_cache_only: true,
               return_char_alignments: false, device: cuda}   # model_name null = model mặc định của WhisperX
  diarize:
    adapter: pyannote
    params: {model: /data/models/speaker-diarization-community-1, device: cuda, exclusive: true,
             ref_min_s: 4.0, ref_max_s: 10.0, ref_min_confidence: 0.7}
    disabled:                          # options.diarize.enabled=false (canon mục 3): venv core, không cần model
      adapter: single_speaker
      params: {ref_min_s: 4.0, ref_max_s: 10.0}
    oom_fallback: {params: {device: cpu}}
    timeout_s: 1200
  translate:
    adapter: qwen25_hf
    params: {model: /data/models/Qwen2.5-7B-Instruct, quant: nf4, batch_lines: 20, context_lines: 3,
             temperature: 0.3, max_new_tokens: 1024}
    oom_fallback:                      # hạ 1 bậc = đổi sang GGUF (canon mục 10)
      adapter: qwen25_gguf
      params: {model_path: /data/models/qwen2.5-7b-instruct-gguf/qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf,
               n_gpu_layers: -1, n_ctx: 8192, batch_lines: 20, context_lines: 3, temperature: 0.3}
               # trỏ vào phần 00001 để nạp file tách đôi: chưa kiểm chứng, chạy thử trong GĐ1
    timeout_s: 1800
  tts:
    adapter: indextts2_vi              # baseline chính GĐ1; GĐ3 đổi sang preset indextts25_vi
    params: {model_dir: /data/models/index-tts-2-vietnamese,
             cfg_path: /data/models/index-tts-2-vietnamese/config.yaml,
             use_fp16: true, use_qwen_emo: false, forced_stop: true, patch_duration_factor: false}
    seed: 1234
    duration: {tolerance: 0.05, max_attempts: 2, min_speed: 1.0, max_speed: 1.3, max_total_speedup: 1.3,
               sec_per_syllable: 0.22, top_db: 40, stretch_engine: atempo, fallback_post_stretch: true}
    oom_fallback: {params: {max_text_tokens_per_segment: 60}}
    timeout_s: 3600
  mix:
    adapter: ffmpeg_mix
    params: {ducking: sidechaincompress, loudnorm_i: -16, loudnorm_tp: -1.0, audio_codec: aac,
             audio_bitrate: 192k, video_codec: copy, stretch_engine: atempo}   # -16 LUFS (canon mục 18)
    timeout_s: 600

presets:                               # --preset <tên>, hoặc options.tts.adapter / options.translation.adapter
  tts:                                 # (canon mục 19). Tên trùng adapter gốc thì dùng khối stages.<khâu>
    f5tts_vi:
      adapter: f5tts_vi
      params: {ckpt_file: /data/models/F5-TTS-Vietnamese-ViVoice/model_last.pt,
               vocab_file: /data/models/F5-TTS-Vietnamese-ViVoice/config.json,   # file này là danh sách ký tự
               vocoder_local_path: /data/models/vocos-mel-24khz,
               model_cfg: F5TTS_Base, vocoder_name: vocos, nfe_step: 32, cfg_strength: 2.0,
               lowercase: true, sec_per_syllable: 0.22}
      oom_fallback: {params: {nfe_step: 16}}
    vixtts:
      adapter: vixtts
      params: {checkpoint_dir: /data/models/viXTTS, language: vi, temperature: 0.3, top_k: 30, top_p: 0.85,
               repetition_penalty: 10.0, length_penalty: 1.0, enable_text_splitting: true}
    indextts25_base:                   # 'vi' có trong bảng ngôn ngữ nhưng chưa huấn luyện: mốc trước fine-tune
      adapter: indextts25_base
      params: {model_dir: /data/models/IndexTTS-2.5, cfg_path: /data/models/IndexTTS-2.5/config.yaml,
               use_bf16: false, forced_stop: true, text_normalization: false, vi_normalize: true,
               lowercase: true}
    indextts25_vi:                     # luôn trỏ checkpoint chính; checkpoint thử nằm ở presets.ckpt.yaml
      adapter: indextts25_vi
      params: {model_dir: /data/models/indextts25_vi/ckpt_main,
               cfg_path: /data/models/indextts25_vi/config.yaml,
               use_bf16: false, forced_stop: true, duration_embedding: false,
               text_normalization: false, vi_normalize: true, lowercase: true}  # giống hệt lúc chuẩn bị dữ liệu
    mms_tts_vie:
      adapter: mms_tts_vie
      params: {model: /data/models/mms-tts-vie, device: cuda}
  translate:
    nllb200:
      adapter: nllb200
      params: {model: /data/models/nllb-200-distilled-600M, src_codes: {en: eng_Latn, zh: zho_Hans},
               tgt_code: vie_Latn, num_beams: 4, max_length: 256}

profiles:                              # --profile; khối stages trên đã là gpu12
  gpu12: {}
  gpu24:
    stages:
      asr: {params: {batch_size: 16, compute_type: float16}}
  cpu_debug:                           # chỉ để thử luồng trên máy không GPU
    stages:
      separate: {params: {model: htdemucs, device: cpu}}
      asr: {params: {model: /data/models/faster-whisper-small, compute_type: int8, batch_size: 1, device: cpu},
            align: {params: {device: cpu}}}
      diarize: {adapter: single_speaker, params: {ref_min_s: 4.0, ref_max_s: 10.0}}
      translate: {adapter: nllb200, params: {model: /data/models/nllb-200-distilled-600M,
                  src_codes: {en: eng_Latn, zh: zho_Hans}, tgt_code: vie_Latn}}
      tts: {adapter: mms_tts_vie, params: {model: /data/models/mms-tts-vie, device: cpu}}

bench:                                 # một CLI (canon mục 18): python -m dubcore.bench run|score|report
  runs_dir: /data/eval/runs            #   --suite <tên> --presets <a,b,c>; kết quả ở /data/eval/runs/{run_id}/
  suites:
    tts:
      testset: /data/eval/bench/tts_v1 # manifest.jsonl kèm sha256: câu vi, target_duration, mẫu giọng en/zh/vi có ref_text
      presets: [indextts2_vi, f5tts_vi, vixtts, indextts25_base, mms_tts_vie]
      duration_modes: [1, 2, 3]        # khoá hệ thống <preset>_m<mức> (canon mục 18); mức không hỗ trợ ghi skipped
      strategies: [none, regenerate, native, post_stretch]   # ép từng chiến lược để so riêng; none = tốc độ tự nhiên
      seeds: [1234]
      asr_judge: /data/models/PhoWhisper-large               # vinai/PhoWhisper-large, chấm CER/WER
      metrics: [cer, wer, secs_wavlm, secs_ecapa, utmos, dur_error, overflow_rate, total_speedup, rtf,
                load_s, vram_peak_gb]
    # Các bộ khác (separate, asr, diarize, translate, e2e, gate, smoke) khai báo cùng dạng.

# Cách dùng:
#   python -m dubcore.run tts --job-dir /data/jobs/job_7k2m9qxa --profile gpu12      (adapter theo options.tts.adapter)
#   python -m dubcore.run tts --job-dir /data/jobs/job_7k2m9qxa --profile gpu12 --preset f5tts_vi
#   python -m dubcore.run synthesize --job-dir /data/jobs/job_7k2m9qxa --profile gpu12 --segments seg_00012,seg_00015
#   python -m dubcore.bench run --suite tts --presets indextts2_vi,f5tts_vi
#   Runner gặp mã thoát 10 (OOM) thì chạy lại khâu một lần với --oom-level 1 (áp oom_fallback).
# Đã kiểm tra trong bộ nhớ (Python 3.11, yaml.safe_load, adapter giả): YAML hợp lệ; resolve_stage cho tts +
# preset f5tts_vi + oom 1 ra {adapter: f5tts_vi, params: {..., nfe_step: 16}, seed, duration, timeout_s},
# không lẫn params của IndexTTS; diarize với options.diarize.enabled=false ra single_speaker ở venv core;
# translate --oom-level 1 ra venv gguf; profile cpu_debug cho asr.align nhận device cpu. Tham số preset
# f5tts_vi đã đối chiếu với chữ ký F5TTSVi.__init__.
```

