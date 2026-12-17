"""Cấu hình của API và worker, đọc từ biến môi trường (pydantic-settings).

Tên biến giữ đúng như `.env.example` của kế hoạch: DATABASE_URL, MIGRATION_DATABASE_URL, REDIS_URL,
SECRET_KEY, API_KEY, DUB_DATA_DIR, DUB_PROFILE, DUB_CONFIG, GPU_MODE, DUB_TRACE, PAYMENT_PROVIDER,
PAYMENT_WEBHOOK_SECRET, SEPAY_BANK, SEPAY_ACCOUNT_NUMBER, SEPAY_ACCOUNT_NAME, SMTP_*, MAIL_FROM,
PUBLIC_BASE_URL, COOKIE_SECURE. Các giới hạn lấy theo Hợp đồng API (mục Quy ước chung) và Thiết kế hệ thống
(Yêu cầu phi chức năng); đổi được bằng biến môi trường cùng tên nhưng mặc định là số của kế hoạch.

Dùng `get_settings()` (có cache) ở mọi nơi; test gọi `get_settings.cache_clear()` sau khi đổi biến môi
trường.
"""

from __future__ import annotations

import logging
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)

# server/app/settings.py -> parents[2] là gốc repo (tương ứng dubbing-vi/ trong kế hoạch).
REPO_ROOT = Path(__file__).resolve().parents[2]

# Profile cho máy dev và CI: cho phép thiếu SECRET_KEY (dùng khoá dev cố định, kèm cảnh báo).
DEV_PROFILES = frozenset({"dev", "cpu_debug"})
DEV_SECRET_KEY = "vidub-dev-secret-key-khong-dung-cho-may-that"

MIB = 1024 * 1024
GIB = 1024 * MIB


class Settings(BaseSettings):
    """Toàn bộ cấu hình chạy của server. Tên trường trùng tên biến môi trường."""

    model_config = SettingsConfigDict(env_file=None, extra="ignore", case_sensitive=True)

    # ---- Kết nối ----
    # Mặc định trỏ tới tên dịch vụ trong docker-compose; máy dev đặt qua scripts/dev-env.sh.
    DATABASE_URL: str = "postgresql+psycopg://dub_app:dub_app@postgres:5432/dub"
    # Role chủ (owner) cho alembic; thiếu thì alembic dùng DATABASE_URL.
    MIGRATION_DATABASE_URL: str | None = None
    REDIS_URL: str = "redis://redis:6379/0"
    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 10
    DB_CONNECT_TIMEOUT_SEC: int = 5

    # ---- Bí mật ----
    SECRET_KEY: SecretStr | None = None
    API_KEY: SecretStr | None = None

    # ---- Dữ liệu, cấu hình pipeline, chế độ chạy ----
    DUB_DATA_DIR: Path = Path("/data")
    DUB_PROFILE: str = "gpu12"
    DUB_CONFIG: Path = REPO_ROOT / "configs" / "pipeline.yaml"
    # Giá mặc định khi CSDL chưa có pricing_settings (trước migration GĐ3), ADR 0212.
    DUB_BILLING_CONFIG: Path = REPO_ROOT / "configs" / "billing.yaml"
    GPU_MODE: Literal["local", "batch"] = "local"
    DUB_TRACE: bool = False

    # ---- Thanh toán ----
    PAYMENT_PROVIDER: Literal["simulated", "sandbox", "sepay"] = "simulated"
    # sandbox: khoá HMAC của X-Signature; sepay: API Key SePay gửi trong "Authorization: Apikey <khoá>".
    PAYMENT_WEBHOOK_SECRET: SecretStr | None = None
    # Tài khoản nhận tiền khi PAYMENT_PROVIDER=sepay (docs/adr/1029): mã ngân hàng theo vietqr.app/banks.json
    # (ví dụ MBBank hoặc BIN 970422), số tài khoản, tên chủ tài khoản (in trên trang chuyển khoản).
    SEPAY_BANK: str | None = None
    SEPAY_ACCOUNT_NUMBER: str | None = None
    SEPAY_ACCOUNT_NAME: str | None = None

    # ---- Gửi thư (docs/adr/1031) ----
    # Để trống SMTP_HOST: thư ghi vào hộp thư thử {DUB_DATA_DIR}/mail/outbox (máy dev, test).
    # Gmail: smtp.gmail.com, 587, starttls; SMTP_USERNAME là địa chỉ Gmail, SMTP_PASSWORD là mật khẩu ứng
    # dụng (App password).
    SMTP_HOST: str | None = None
    SMTP_PORT: int = 587
    SMTP_SECURITY: Literal["starttls", "ssl", "none"] = "starttls"
    SMTP_USERNAME: str | None = None
    SMTP_PASSWORD: SecretStr | None = None
    SMTP_TIMEOUT_SEC: float = 20.0
    SMTP_MAX_ATTEMPTS: int = 3
    # Người gửi; nhiều máy chủ (Gmail) chỉ nhận địa chỉ trùng tài khoản đăng nhập SMTP.
    MAIL_FROM: str = "ViDub <no-reply@vidub.local>"
    # Địa chỉ web người dùng mở, dùng cho liên kết trong thư (ví dụ https://vidub.example.com); để trống thì
    # lấy theo request (đúng khi đi qua Nginx hoặc Vite giữ Host).
    PUBLIC_BASE_URL: str | None = None

    # ---- Cookie ----
    # None (hoặc "auto") = thêm cờ Secure khi request đi qua HTTPS (uvicorn --proxy-headers).
    COOKIE_SECURE: bool | None = None

    # ---- Băm mật khẩu argon2id (khoảng 100–200 ms mỗi lần trên máy demo) ----
    PASSWORD_HASH_TIME_COST: int = 6
    PASSWORD_HASH_MEMORY_KIB: int = 65536
    PASSWORD_HASH_PARALLELISM: int = 4
    PASSWORD_MIN_LENGTH: int = 8
    PASSWORD_MAX_LENGTH: int = 128

    # ---- Giới hạn file ----
    MAX_UPLOAD_MB: int = 2048
    MAX_MEDIA_DURATION_SEC: float = 1800.0
    VOICE_SAMPLE_MAX_MB: int = 10
    VOICE_UPLOAD_MIN_SEC: float = 5.0
    VOICE_UPLOAD_MAX_SEC: float = 15.0
    REF_AUDIO_MIN_SEC: float = 3.0
    REF_AUDIO_MAX_SEC: float = 15.0
    VOICE_NORMALIZED_MAX_SEC: float = 10.0
    PREVIEW_MAX_CHARS: int = 200
    FFMPEG_TIMEOUT_SEC: float = 15.0

    # ---- Hàng đợi ----
    MAX_ACTIVE_JOBS: int = 5
    MAX_ACTIVE_JOBS_PER_USER: int = 2

    # ---- Đĩa /data ----
    DISK_MIN_FREE_GB: float = 20.0
    DISK_LOW_GB: float = 50.0

    # ---- Worker ----
    WORKER_HEARTBEAT_TIMEOUT_SEC: int = 30
    WORKER_HEARTBEAT_INTERVAL_SEC: int = 10

    # ---- Phiên đăng nhập ----
    SESSION_REMEMBER_DAYS: int = 7
    SESSION_MAX_AGE_DAYS: int = 7
    ADMIN_SESSION_HOURS: int = 8
    LAST_ACTIVE_UPDATE_SEC: int = 300

    # ---- Giới hạn tần suất (Redis, cửa sổ trượt) ----
    LOGIN_MAX_CONSECUTIVE_FAILURES: int = 3
    LOGIN_LOCK_SEC: int = 60
    LOGIN_FAIL_DELAY_SEC: float = 1.0
    LOGIN_IP_MAX_FAILURES: int = 20
    LOGIN_IP_WINDOW_SEC: int = 15 * 60
    REGISTER_IP_PER_HOUR: int = 5
    PASSWORD_RESET_EMAIL_PER_HOUR: int = 3
    VERIFY_EMAIL_RESEND_PER_HOUR: int = 3
    ORDERS_USER_PER_HOUR: int = 10
    TTS_PREVIEW_USER_PER_HOUR: int = 30

    # ---- Token qua email ----
    PASSWORD_RESET_TOKEN_MINUTES: int = 30
    VERIFY_EMAIL_TOKEN_HOURS: int = 24

    # ---- Phân trang ----
    PAGE_SIZE_DEFAULT: int = 20
    PAGE_SIZE_MAX: int = 100
    SEGMENTS_PAGE_SIZE: int = 1000
    VOICES_PAGE_SIZE_MAX: int = 200

    # ---- SSE ----
    SSE_PING_SEC: int = 15
    SSE_RETRY_MS: int = 3000
    EVENTS_STREAM_MAXLEN: int = 1000

    @field_validator("COOKIE_SECURE", mode="before")
    @classmethod
    def _cookie_secure_auto(cls, value: Any) -> Any:
        """Nhận "auto" hoặc chuỗi rỗng là tự động theo scheme của request."""
        if isinstance(value, str) and value.strip().lower() in {"", "auto"}:
            return None
        return value

    @field_validator(
        "SECRET_KEY",
        "API_KEY",
        "PAYMENT_WEBHOOK_SECRET",
        "SEPAY_BANK",
        "SEPAY_ACCOUNT_NUMBER",
        "SEPAY_ACCOUNT_NAME",
        "SMTP_HOST",
        "SMTP_USERNAME",
        "SMTP_PASSWORD",
        "PUBLIC_BASE_URL",
        mode="before",
    )
    @classmethod
    def _empty_secret_is_none(cls, value: Any) -> Any:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    # ---- Giá trị suy ra ----
    @property
    def is_dev_profile(self) -> bool:
        return self.DUB_PROFILE in DEV_PROFILES

    @property
    def migration_database_url(self) -> str:
        return self.MIGRATION_DATABASE_URL or self.DATABASE_URL

    @property
    def max_upload_bytes(self) -> int:
        return self.MAX_UPLOAD_MB * MIB

    @property
    def voice_sample_max_bytes(self) -> int:
        return self.VOICE_SAMPLE_MAX_MB * MIB

    @property
    def disk_min_free_bytes(self) -> int:
        return int(self.DISK_MIN_FREE_GB * GIB)

    @property
    def disk_low_bytes(self) -> int:
        return int(self.DISK_LOW_GB * GIB)

    def secret_key(self) -> str:
        """Khoá ký cookie và mã hoá TOTP.

        Thiếu SECRET_KEY thì chỉ profile dev, cpu_debug được chạy bằng khoá dev cố định; profile khác
        báo lỗi ngay để máy thật không chạy với khoá đoán được.
        """
        if self.SECRET_KEY is not None:
            return self.SECRET_KEY.get_secret_value()
        if self.is_dev_profile:
            _warn_dev_secret_once()
            return DEV_SECRET_KEY
        raise RuntimeError(
            "Thiếu biến môi trường SECRET_KEY. Đặt SECRET_KEY (chuỗi ngẫu nhiên dài) trước khi chạy API "
            f"với profile {self.DUB_PROFILE}."
        )

    def api_key(self) -> str | None:
        """Khoá cho header X-API-Key; None nghĩa là tắt đăng nhập bằng khoá."""
        return self.API_KEY.get_secret_value() if self.API_KEY is not None else None


_dev_secret_warned = False


def _warn_dev_secret_once() -> None:
    global _dev_secret_warned
    if not _dev_secret_warned:
        _dev_secret_warned = True
        logger.warning("Chưa đặt SECRET_KEY: đang dùng khoá dev cố định, chỉ dùng cho máy dev và CI.")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Settings dùng chung (đọc biến môi trường một lần)."""
    return Settings()
