"""Schema của router system (Hợp đồng API, Hệ thống).

- GET /health/live, GET /health: `HealthLiveResponse`, `HealthResponse` (công khai).
- GET /system/status: `SystemStatusResponse` (quản trị; trạng thái GPU đọc từ heartbeat worker trong Redis).
- GET /system/capabilities: `CapabilitiesResponse` (người dùng; adapter từ registry qua
  worker:gpu:capabilities).
- POST /system/cleanup: `CleanupRequest` -> `CleanupResponse` (quản trị).
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, StrictBool

from app.schemas.common import RequestModel, UtcDateTime

DbCheck = Literal["ok", "error"]
WorkerCheck = Literal["ok", "offline", "error"]
DiskCheck = Literal["ok", "low", "error"]


class HealthLiveResponse(BaseModel):
    status: Literal["ok"] = "ok"


class HealthChecks(BaseModel):
    database: DbCheck
    redis: DbCheck
    gpu_worker: WorkerCheck = Field(description="offline khi mất heartbeat quá 30 giây")
    cpu_worker: WorkerCheck = Field(description="offline khi mất heartbeat quá 30 giây")
    disk: DiskCheck = Field(description="low khi ổ /data còn dưới 50 GB")


class HealthResponse(BaseModel):
    """ok: mọi thành phần chạy; degraded: worker mất heartbeat hoặc ổ còn dưới 50 GB; down (503): không kết
    nối được PostgreSQL hoặc Redis. Không trả đường dẫn, phiên bản hay thông tin job."""

    status: Literal["ok", "degraded", "down"]
    checks: HealthChecks
    gpu_last_heartbeat: UtcDateTime | None
    time: UtcDateTime


# ---- GET /system/status ----
StageNameLiteral = Literal["extract", "separate", "asr", "diarize", "translate", "tts", "mix"]


class SystemGpu(BaseModel):
    """Trạng thái GPU do worker GPU ghi vào worker:gpu:status mỗi 10 giây (pynvml); API không chạm GPU.
    Các trường đo được là null khi worker chưa từng ghi heartbeat."""

    name: str | None = Field(examples=["NVIDIA GeForce RTX 3060"])
    memory_total_mb: int | None = Field(examples=[12288])
    memory_used_mb: int | None = Field(examples=[7840])
    utilization_percent: int | None = Field(ge=0, le=100, examples=[87])
    online: bool
    last_heartbeat: UtcDateTime | None
    current_job_id: str | None = Field(examples=["job_7k2m9qxa"])
    current_stage: StageNameLiteral | None = Field(examples=["tts"])
    current_adapter: str | None = Field(
        description="Adapter thật sự đang chạy (job có thể chọn adapter khác mặc định)",
        examples=["indextts25_vi"],
    )


class SystemCpuWorker(BaseModel):
    online: bool
    last_heartbeat: UtcDateTime | None


class SystemQueueItem(BaseModel):
    """Job queued hoặc running, position theo created_at (từ 1); job đầu là job đang được đẩy khâu GPU."""

    job_id: str = Field(examples=["job_7k2m9qxa"])
    title: str = Field(examples=["phim_mau_01"])
    owner_id: str = Field(examples=["usr_4k8m2q7x"])
    owner_name: str = Field(examples=["Minh Anh"])
    status: Literal["queued", "running"]
    current_stage: StageNameLiteral | None = Field(examples=["tts"])
    position: int = Field(ge=1, examples=[1])


class SystemQueue(BaseModel):
    items: list[SystemQueueItem]
    tasks_queued: int = Field(ge=0, description="Số task lẻ đang queued", examples=[1])


class SystemModel(BaseModel):
    adapter: str = Field(examples=["indextts25_vi"])
    model: str | None = Field(examples=["ckpt_main"])


class SystemModels(BaseModel):
    """Adapter mặc định của từng khâu theo configs/pipeline.yaml và profile đang chạy."""

    separate: SystemModel
    asr: SystemModel
    diarize: SystemModel
    translate: SystemModel
    tts: SystemModel
    mix: SystemModel


class SystemStorage(BaseModel):
    data_dir: str = Field(examples=["/data"])
    free_gb: float = Field(
        ge=0, description="Chỗ trống của DUB_DATA_DIR (GB, 1 chữ số thập phân)", examples=[182.4]
    )


class SystemStatusResponse(BaseModel):
    version: str = Field(description="Phiên bản API", examples=["1.0.0"])
    profile: str = Field(examples=["gpu12"])
    gpu: SystemGpu
    cpu_worker: SystemCpuWorker
    queue: SystemQueue
    models: SystemModels
    storage: SystemStorage
    time: UtcDateTime


# ---- GET /system/capabilities ----
DurationMode = Literal[1, 2, 3]


class TtsAdapterCapability(BaseModel):
    name: str = Field(examples=["indextts25_vi"])
    default: bool = Field(description="Adapter TTS mặc định trong configs/pipeline.yaml")
    clone: bool = Field(description="Clone được giọng từ mẫu")
    needs_ref_text: bool = Field(description="Cần lời của đoạn mẫu (chỉ dùng được khi mọi nhân vật ở clone)")
    duration_modes: list[DurationMode] = Field(
        description="1: núm tốc độ; 2: điều khiển gốc; 3: embedding thời lượng (indextts25_vi)",
        examples=[[1, 2]],
    )
    duration_factor_range: tuple[float, float] | None = Field(
        description="[min, max] của duration_factor = 1 / speed; null khi adapter không có núm tốc độ",
        examples=[[0.5, 2.0]],
    )
    languages: list[str] = Field(examples=[["vi"]])
    available: bool = Field(description="false khi venv chưa cài hoặc worker GPU chưa từng chạy")


class TranslateAdapterCapability(BaseModel):
    name: str = Field(examples=["qwen25_hf"])
    default: bool
    languages: list[str] = Field(description="Ngôn ngữ nguồn dịch được", examples=[["en", "zh"]])
    uses_context: bool = Field(description="Dịch có ngữ cảnh (câu trước sau, ma trận xưng hô)")
    respects_max_chars: bool = Field(description="Tôn trọng vi_max_chars")
    available: bool


class CapabilitiesTts(BaseModel):
    """Adapter TTS mặc định và khả năng điều khiển thời lượng của nó."""

    engine: str = Field(examples=["indextts25_vi"])
    duration_modes: list[DurationMode] = Field(examples=[[1, 2]])
    duration_factor_range: tuple[float, float] | None = Field(examples=[[0.5, 2.0]])


class CapabilitiesAdapters(BaseModel):
    tts: list[TtsAdapterCapability]
    translate: list[TranslateAdapterCapability]


class CapabilitiesBilling(BaseModel):
    """Cài đặt giá hiện hành (cùng nghĩa với GET /admin/billing/settings)."""

    credits_per_minute: int = Field(ge=1, examples=[1])
    signup_bonus: int = Field(ge=0, examples=[10])
    rounding: Literal["ceil_minute"] = Field(description="Làm tròn lên theo phút", examples=["ceil_minute"])
    extra_version: Literal["same_as_new", "half_price", "free"]
    rerun_edited: Literal["free", "full_price"]
    credit_expiry: Literal["none", "12_months", "6_months"]


class CapabilitiesLimits(BaseModel):
    max_upload_mb: int = Field(examples=[500])
    max_media_duration: float = Field(description="Giây", examples=[600])
    max_active_jobs: int = Field(examples=[5])
    max_active_jobs_per_user: int = Field(examples=[2])
    voice_sample_seconds: tuple[float, float] = Field(
        description="[min, max] giây của mẫu giọng", examples=[[5, 15]]
    )
    preview_max_chars: int = Field(examples=[200])


class CapabilitiesResponse(BaseModel):
    source_langs: list[Literal["auto", "en", "zh"]] = Field(examples=[["auto", "en", "zh"]])
    tts: CapabilitiesTts
    adapters: CapabilitiesAdapters
    billing: CapabilitiesBilling
    diarize: bool = Field(description="Có tách nhân vật (adapter diarize khác single_speaker)")
    limits: CapabilitiesLimits


# ---- POST /system/cleanup ----
class CleanupRequest(RequestModel):
    """Dọn file trung gian của job completed, failed, cancelled cũ hơn older_than_days (bỏ qua job mẫu).
    Mặc định an toàn: dry_run true, archive false (ADR 0643)."""

    older_than_days: int = Field(
        default=30, ge=1, le=3650, description="14, 30 (khuyên dùng) hoặc 60", examples=[30]
    )
    dry_run: StrictBool = Field(default=True, description="true: chỉ tính, không xoá", examples=[True])
    archive: StrictBool = Field(
        default=False,
        description="true (“Dọn sâu”): xoá thêm stems/, tts/, refs/ và đặt archived=true",
        examples=[False],
    )


class CleanupResponse(BaseModel):
    dry_run: bool
    older_than_days: int = Field(examples=[30])
    archive: bool
    jobs: int = Field(ge=0, description="Số job được (hoặc sẽ được) dọn", examples=[12])
    archived_jobs: int = Field(ge=0, description="Số job vừa được lưu trữ", examples=[0])
    freed_bytes: int = Field(ge=0, examples=[8123456789])
