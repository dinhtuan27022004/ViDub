"""Giới hạn tần suất bằng Redis (cửa sổ trượt) và khoá tạm đăng nhập."""

from __future__ import annotations

from typing import Any

import pytest

from app.auth.ratelimit import (
    LoginThrottle,
    RateRule,
    SlidingWindow,
    ensure_not_limited,
    login_ip_failures,
    orders_user,
    password_reset_email,
    register_ip,
    tts_preview_user,
    verify_email_resend_user,
)
from app.core.enums import LoginScope
from app.core.timeutil import FakeClock
from app.errors import ApiError


def test_spec_limits() -> None:
    assert (register_ip().limit, register_ip().window_sec) == (5, 3600)
    assert (password_reset_email().limit, password_reset_email().window_sec) == (3, 3600)
    assert (verify_email_resend_user().limit, verify_email_resend_user().window_sec) == (3, 3600)
    assert (orders_user().limit, orders_user().window_sec) == (10, 3600)
    assert (tts_preview_user().limit, tts_preview_user().window_sec) == (30, 3600)
    assert (login_ip_failures().limit, login_ip_failures().window_sec) == (20, 900)


def test_sliding_window_blocks_and_recovers(redis_client: Any, fake_clock: FakeClock) -> None:
    window = SlidingWindow(RateRule("thu_nghiem", 3, 60))
    for _ in range(3):
        window.hit("1.2.3.4")
        fake_clock.advance(10)
    with pytest.raises(ApiError) as info:
        window.hit("1.2.3.4")
    error = info.value
    assert error.code == "RATE_LIMITED"
    assert error.status_code == 429
    # Lần đầu ở t=0, đang ở t=30: còn 30 giây.
    assert error.details == {"retry_after": 30}
    assert error.headers == {"Retry-After": "30"}
    # Đối tượng khác không bị ảnh hưởng.
    window.hit("5.6.7.8")
    fake_clock.advance(31)
    window.hit("1.2.3.4")  # lần đầu đã ra khỏi cửa sổ


def test_blocked_attempts_are_not_counted(redis_client: Any, fake_clock: FakeClock) -> None:
    window = SlidingWindow(RateRule("khong_dem_lan_bi_chan", 2, 100))
    window.hit("x")
    window.hit("x")
    for _ in range(5):
        with pytest.raises(ApiError):
            window.hit("x")
    fake_clock.advance(101)
    window.hit("x")
    window.hit("x")


def test_check_and_record(redis_client: Any, fake_clock: FakeClock) -> None:
    window = SlidingWindow(RateRule("ghi_khong_kiem", 2, 60))
    window.check("y")
    window.record("y")
    window.record("y")
    window.record("y")  # record luôn ghi
    assert window.retry_after("y") == 60
    with pytest.raises(ApiError):
        window.check("y")
    window.reset("y")
    window.check("y")


def test_keys_do_not_contain_raw_subject(redis_client: Any) -> None:
    window = SlidingWindow(RateRule("an_email", 1, 60))
    window.hit("minhanh@example.com")
    keys = redis_client.keys("rl:*")
    assert keys and all("minhanh" not in key for key in keys)


def test_ensure_not_limited_register_ip(redis_client: Any, fake_clock: FakeClock) -> None:
    for _ in range(5):
        ensure_not_limited(register_ip(), "10.0.0.1")
    with pytest.raises(ApiError) as info:
        ensure_not_limited(register_ip(), "10.0.0.1")
    assert info.value.details["retry_after"] == 3600


def test_login_lock_after_three_consecutive_failures(redis_client: Any, fake_clock: FakeClock) -> None:
    throttle = LoginThrottle()
    email = "minhanh@example.com"
    for _ in range(2):
        throttle.check(LoginScope.USER, email, "1.1.1.1")
        assert throttle.record_failure(LoginScope.USER, email, "1.1.1.1") is False
    throttle.check(LoginScope.USER, email, "1.1.1.1")
    assert throttle.record_failure(LoginScope.USER, email, "1.1.1.1") is True
    with pytest.raises(ApiError) as info:
        throttle.check(LoginScope.USER, email, "1.1.1.1")
    assert info.value.details == {"retry_after": 60}
    # Không phân biệt hoa thường, khu admin đếm riêng.
    with pytest.raises(ApiError):
        throttle.check(LoginScope.USER, "MinhAnh@Example.com", "2.2.2.2")
    throttle.check(LoginScope.ADMIN, email, "2.2.2.2")
    fake_clock.advance(45)
    with pytest.raises(ApiError) as info:
        throttle.check(LoginScope.USER, email, "1.1.1.1")
    assert info.value.details == {"retry_after": 15}
    fake_clock.advance(16)
    throttle.check(LoginScope.USER, email, "1.1.1.1")


def test_login_success_resets_streak(redis_client: Any, fake_clock: FakeClock) -> None:
    throttle = LoginThrottle()
    email = "nam@example.com"
    throttle.record_failure(LoginScope.ADMIN, email, "3.3.3.3")
    throttle.record_failure(LoginScope.ADMIN, email, "3.3.3.3")
    throttle.record_success(LoginScope.ADMIN, email)
    assert throttle.record_failure(LoginScope.ADMIN, email, "3.3.3.3") is False
    assert throttle.record_failure(LoginScope.ADMIN, email, "3.3.3.3") is False
    throttle.check(LoginScope.ADMIN, email, "3.3.3.3")


def test_unknown_email_is_counted_the_same(redis_client: Any, fake_clock: FakeClock) -> None:
    throttle = LoginThrottle()
    for _ in range(3):
        throttle.record_failure(LoginScope.USER, "khong-ton-tai@example.com", "4.4.4.4")
    with pytest.raises(ApiError):
        throttle.check(LoginScope.USER, "khong-ton-tai@example.com", "4.4.4.4")


def test_login_ip_limit_20_failures_in_15_minutes(redis_client: Any, fake_clock: FakeClock) -> None:
    throttle = LoginThrottle()
    for index in range(20):
        # Mỗi email chỉ sai một lần nên không bị khoá theo email.
        throttle.record_failure(LoginScope.USER, f"u{index}@example.com", "9.9.9.9")
        fake_clock.advance(1)
    with pytest.raises(ApiError) as info:
        throttle.check(LoginScope.USER, "moi@example.com", "9.9.9.9")
    assert info.value.details["retry_after"] == 900 - 20
    throttle.check(LoginScope.USER, "moi@example.com", "8.8.8.8")
    fake_clock.advance(900)
    throttle.check(LoginScope.USER, "moi@example.com", "9.9.9.9")
