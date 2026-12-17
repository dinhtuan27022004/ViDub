"""Giới hạn tần suất bằng Redis, cửa sổ trượt.

Vượt giới hạn thì 429 RATE_LIMITED kèm header Retry-After và details.retry_after (giây).

Quy tắc của Hợp đồng API (Quy ước chung, Giới hạn tần suất):
- Đăng nhập (/auth/login và /admin/auth/login, mỗi khu đếm riêng): sai 3 lần liên tiếp với cùng email thì
  tạm dừng 1 phút, kể cả khi lần sau đúng; đăng nhập đúng đưa bộ đếm về 0; email chưa có tài khoản vẫn bị đếm.
  Cộng giới hạn 20 lần sai trong 15 phút theo IP. Dùng `LoginThrottle`.
- Đăng ký 5 lần mỗi giờ mỗi IP; đặt lại mật khẩu 3 lần mỗi giờ mỗi email; gửi lại thư xác minh 3 lần mỗi giờ;
  tạo đơn 10 lần mỗi giờ mỗi tài khoản; POST /tts/preview 30 lần mỗi giờ mỗi tài khoản. Dùng `SlidingWindow`
  với các quy tắc dựng sẵn ở dưới (`register_ip()`, `orders_user()`...).

Giờ lấy từ app.core.timeutil (test thay được bằng đồng hồ giả); khoá Redis chứa băm SHA-256 của email hoặc
IP để không lộ dữ liệu trong Redis.
"""

from __future__ import annotations

import hashlib
import math
import secrets
from dataclasses import dataclass
from typing import Any, cast

import redis

from app.core.enums import LoginScope
from app.core.redis import get_redis
from app.core.timeutil import now_ms
from app.errors import rate_limited
from app.settings import get_settings

KEY_PREFIX = "rl:"

# Cửa sổ trượt: xoá mục cũ, đếm, thêm mục mới nếu còn chỗ. Trả 0 khi cho qua, ngược lại số mili giây phải chờ.
# ARGV: now_ms, window_ms, limit, member, mode (hit | check | record)
_SLIDING_WINDOW_LUA = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])
local member = ARGV[4]
local mode = ARGV[5]
redis.call('ZREMRANGEBYSCORE', key, '-inf', now - window)
local count = redis.call('ZCARD', key)
if mode == 'record' or (mode == 'hit' and count < limit) then
  redis.call('ZADD', key, now, member)
  redis.call('PEXPIRE', key, window)
  return 0
end
if count < limit then
  return 0
end
local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
local wait = tonumber(oldest[2]) + window - now
if wait < 1 then wait = 1 end
return wait
"""

# Ghi một lần đăng nhập sai liên tiếp; đủ ngưỡng thì đặt khoá tạm (giá trị là mốc hết khoá, mili giây).
# KEYS: fail_key, lock_key. ARGV: now_ms, max_failures, lock_ms, fail_ttl_ms. Trả 1 nếu vừa khoá.
_LOGIN_FAILURE_LUA = """
local count = redis.call('INCR', KEYS[1])
redis.call('PEXPIRE', KEYS[1], ARGV[4])
if count >= tonumber(ARGV[2]) then
  redis.call('SET', KEYS[2], tonumber(ARGV[1]) + tonumber(ARGV[3]), 'PX', tonumber(ARGV[3]) + 60000)
  redis.call('DEL', KEYS[1])
  return 1
end
return 0
"""


def _digest(value: str) -> str:
    return hashlib.sha256(value.strip().lower().encode("utf-8")).hexdigest()[:32]


@dataclass(frozen=True, slots=True)
class RateRule:
    """Một quy tắc: tối đa `limit` lần trong `window_sec` giây cho mỗi đối tượng (IP, email, tài khoản)."""

    name: str
    limit: int
    window_sec: int


def register_ip() -> RateRule:
    return RateRule("register_ip", get_settings().REGISTER_IP_PER_HOUR, 3600)


def password_reset_email() -> RateRule:
    return RateRule("password_reset_email", get_settings().PASSWORD_RESET_EMAIL_PER_HOUR, 3600)


def verify_email_resend_user() -> RateRule:
    return RateRule("verify_email_resend_user", get_settings().VERIFY_EMAIL_RESEND_PER_HOUR, 3600)


def orders_user() -> RateRule:
    return RateRule("orders_user", get_settings().ORDERS_USER_PER_HOUR, 3600)


def tts_preview_user() -> RateRule:
    return RateRule("tts_preview_user", get_settings().TTS_PREVIEW_USER_PER_HOUR, 3600)


def login_ip_failures() -> RateRule:
    settings = get_settings()
    return RateRule("login_ip_failures", settings.LOGIN_IP_MAX_FAILURES, settings.LOGIN_IP_WINDOW_SEC)


class SlidingWindow:
    """Bộ đếm cửa sổ trượt trên một ZSET Redis cho mỗi (quy tắc, đối tượng)."""

    def __init__(self, rule: RateRule, client: redis.Redis | None = None) -> None:
        self.rule = rule
        self._client = client

    @property
    def redis(self) -> redis.Redis:
        return self._client or get_redis()

    def key(self, subject: str) -> str:
        return f"{KEY_PREFIX}{self.rule.name}:{_digest(subject)}"

    def _run(self, subject: str, mode: str) -> int:
        member = f"{now_ms()}-{secrets.token_hex(4)}"
        result = self.redis.eval(
            _SLIDING_WINDOW_LUA,
            1,
            self.key(subject),
            str(now_ms()),
            str(self.rule.window_sec * 1000),
            str(self.rule.limit),
            member,
            mode,
        )
        return int(cast(Any, result))

    def retry_after(self, subject: str) -> int:
        """0 nếu còn được thử; ngược lại số giây phải chờ (không ghi gì)."""
        wait_ms = self._run(subject, "check")
        return math.ceil(wait_ms / 1000) if wait_ms > 0 else 0

    def check(self, subject: str) -> None:
        """Ném 429 khi đã đủ giới hạn (không đếm thêm)."""
        wait = self.retry_after(subject)
        if wait > 0:
            raise rate_limited(wait)

    def hit(self, subject: str) -> None:
        """Đếm một lần; vượt giới hạn thì ném 429 và không đếm lần này."""
        wait_ms = self._run(subject, "hit")
        if wait_ms > 0:
            raise rate_limited(math.ceil(wait_ms / 1000))

    def record(self, subject: str) -> None:
        """Đếm một lần mà không kiểm (ví dụ ghi một lần đăng nhập sai)."""
        self._run(subject, "record")

    def reset(self, subject: str) -> None:
        self.redis.delete(self.key(subject))


class LoginThrottle:
    """Khoá tạm đăng nhập theo email (mỗi khu user/admin) và giới hạn lần sai theo IP.

    Dùng trong endpoint đăng nhập:

        throttle = LoginThrottle()
        throttle.check(LoginScope.USER, email, ip)            # 429 nếu đang tạm dừng
        if not ok:
            throttle.record_failure(LoginScope.USER, email, ip)
            time.sleep(settings.LOGIN_FAIL_DELAY_SEC)          # sai thì chậm 1 giây
            raise ApiError("INVALID_CREDENTIALS")
        throttle.record_success(LoginScope.USER, email)
    """

    def __init__(self, client: redis.Redis | None = None) -> None:
        self._client = client
        self._ip_window = SlidingWindow(login_ip_failures(), client)

    @property
    def redis(self) -> redis.Redis:
        return self._client or get_redis()

    @staticmethod
    def _fail_key(scope: LoginScope | str, email: str) -> str:
        return f"{KEY_PREFIX}login_fail:{LoginScope(scope).value}:{_digest(email)}"

    @staticmethod
    def _lock_key(scope: LoginScope | str, email: str) -> str:
        return f"{KEY_PREFIX}login_lock:{LoginScope(scope).value}:{_digest(email)}"

    def retry_after(self, scope: LoginScope | str, email: str, ip: str) -> int:
        """Số giây còn phải chờ (0 nếu được thử); lấy lớn nhất giữa khoá theo email và giới hạn theo IP."""
        wait = 0
        raw = self.redis.get(self._lock_key(scope, email))
        if raw is not None:
            remaining_ms = int(cast(Any, raw)) - now_ms()
            if remaining_ms > 0:
                wait = math.ceil(remaining_ms / 1000)
        return max(wait, self._ip_window.retry_after(ip))

    def check(self, scope: LoginScope | str, email: str, ip: str) -> None:
        """Ném 429 RATE_LIMITED khi email đang bị tạm dừng hoặc IP đã sai quá nhiều."""
        wait = self.retry_after(scope, email, ip)
        if wait > 0:
            raise rate_limited(wait)

    def record_failure(self, scope: LoginScope | str, email: str, ip: str) -> bool:
        """Ghi một lần sai; trả True nếu lần này làm email bị tạm dừng."""
        settings = get_settings()
        locked = self.redis.eval(
            _LOGIN_FAILURE_LUA,
            2,
            self._fail_key(scope, email),
            self._lock_key(scope, email),
            str(now_ms()),
            str(settings.LOGIN_MAX_CONSECUTIVE_FAILURES),
            str(settings.LOGIN_LOCK_SEC * 1000),
            str(24 * 3600 * 1000),
        )
        self._ip_window.record(ip)
        return bool(int(cast(Any, locked)))

    def record_success(self, scope: LoginScope | str, email: str) -> None:
        """Đăng nhập đúng: xoá chuỗi sai liên tiếp của email."""
        self.redis.delete(self._fail_key(scope, email))

    def reset(self, scope: LoginScope | str, email: str, ip: str | None = None) -> None:
        self.redis.delete(self._fail_key(scope, email), self._lock_key(scope, email))
        if ip is not None:
            self._ip_window.reset(ip)


def ensure_not_limited(rule: RateRule, subject: str, *, client: redis.Redis | None = None) -> None:
    """Đếm một lần theo quy tắc; vượt giới hạn thì ném 429 (dùng cho đăng ký, tạo đơn, preview...)."""
    SlidingWindow(rule, client).hit(subject)


__all__ = [
    "LoginThrottle",
    "RateRule",
    "SlidingWindow",
    "ensure_not_limited",
    "login_ip_failures",
    "orders_user",
    "password_reset_email",
    "register_ip",
    "tts_preview_user",
    "verify_email_resend_user",
]
