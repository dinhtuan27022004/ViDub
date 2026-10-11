"""Thời gian của hệ thống.

- Thời điểm lưu và trả về theo UTC, dạng ISO 8601 "2026-10-07T10:35:02Z" (`iso_utc`).
- "Hôm nay", "tháng này" và bộ lọc from/to dạng 2026-10-01 tính trọn ngày theo Asia/Ho_Chi_Minh.
- Thời gian trong media là giây, số thực, làm tròn 2 chữ số (`round_media_time`).
- Mọi code Python lấy giờ hiện tại qua `utcnow()` để test thay được bằng đồng hồ giả (`set_clock`).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")

Clock = Callable[[], datetime]


def _system_clock() -> datetime:
    return datetime.now(UTC)


_clock: Clock = _system_clock


def utcnow() -> datetime:
    """Giờ hiện tại, có múi giờ UTC."""
    value = _clock()
    if value.tzinfo is None:
        raise RuntimeError("Đồng hồ phải trả datetime có múi giờ")
    return value.astimezone(UTC)


def set_clock(clock: Clock | None) -> None:
    """Thay đồng hồ (test); None trả về đồng hồ hệ thống."""
    global _clock
    _clock = clock or _system_clock


def now_ms() -> int:
    """Giờ hiện tại tính bằng mili giây kể từ epoch (dùng cho bộ đếm Redis)."""
    return int(utcnow().timestamp() * 1000)


def ensure_utc(value: datetime) -> datetime:
    """Gắn UTC cho datetime không múi giờ (giá trị từ CSDL luôn có múi giờ)."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def iso_utc(value: datetime | None) -> str | None:
    """ "2026-10-07T10:35:02Z" (UTC, bỏ phần lẻ của giây); None giữ None."""
    if value is None:
        return None
    return ensure_utc(value).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def now_iso() -> str:
    """Giờ hiện tại dạng ISO 8601 UTC, dùng cho trường at của sự kiện."""
    result = iso_utc(utcnow())
    assert result is not None
    return result


def parse_iso_utc(value: str) -> datetime:
    """Đọc chuỗi ISO 8601 (có "Z" hoặc độ lệch múi giờ) thành datetime UTC."""
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return ensure_utc(parsed)


def round_media_time(value: float | None) -> float | None:
    """Thời gian trong media: giây, làm tròn 2 chữ số (10 ms), ví dụ 83.42."""
    if value is None:
        return None
    return round(float(value), 2)


def vn_today() -> date:
    """Ngày hiện tại theo giờ Asia/Ho_Chi_Minh."""
    return utcnow().astimezone(VN_TZ).date()


def vn_day_start_utc(day: date) -> datetime:
    """00:00 giờ Việt Nam của một ngày, đổi sang UTC."""
    return datetime.combine(day, time.min, tzinfo=VN_TZ).astimezone(UTC)


def vn_day_bounds(day: date) -> tuple[datetime, datetime]:
    """[đầu ngày, đầu ngày hôm sau) theo giờ Việt Nam, giá trị UTC."""
    return vn_day_start_utc(day), vn_day_start_utc(day + timedelta(days=1))


def vn_date_range(from_day: date | None, to_day: date | None) -> tuple[datetime | None, datetime | None]:
    """Bộ lọc from, to dạng 2026-10-01 lấy trọn ngày: [from 00:00, to+1 00:00) giờ Việt Nam, giá trị UTC.

    Ném ValueError khi from sau to (endpoint đổi thành 400 VALIDATION_ERROR).
    """
    if from_day is not None and to_day is not None and from_day > to_day:
        raise ValueError("from phải trước hoặc bằng to")
    start = vn_day_start_utc(from_day) if from_day is not None else None
    end = vn_day_start_utc(to_day + timedelta(days=1)) if to_day is not None else None
    return start, end


def vn_month_start_utc(day: date | None = None) -> datetime:
    """Đầu tháng (giờ Việt Nam) chứa `day` (mặc định hôm nay), giá trị UTC."""
    day = day or vn_today()
    return vn_day_start_utc(day.replace(day=1))


def vn_week_start_utc(day: date | None = None) -> datetime:
    """Đầu tuần (thứ Hai, giờ Việt Nam) chứa `day` (mặc định hôm nay), giá trị UTC."""
    day = day or vn_today()
    return vn_day_start_utc(day - timedelta(days=day.weekday()))


def vn_last_days(n: int, today: date | None = None) -> list[date]:
    """n ngày gần nhất kể cả hôm nay (giờ Việt Nam), cũ nhất trước; dùng cho biểu đồ 10 ngày, 14d..."""
    today = today or vn_today()
    return [today - timedelta(days=offset) for offset in range(n - 1, -1, -1)]


class FakeClock:
    """Đồng hồ giả cho test: `clock = FakeClock(datetime(...)); set_clock(clock); clock.advance(61)`."""

    def __init__(self, start: datetime | None = None) -> None:
        self._now = ensure_utc(start) if start is not None else _system_clock()

    def __call__(self) -> datetime:
        return self._now

    def advance(self, seconds: float) -> datetime:
        self._now += timedelta(seconds=seconds)
        return self._now

    def set(self, value: datetime) -> None:
        self._now = ensure_utc(value)
