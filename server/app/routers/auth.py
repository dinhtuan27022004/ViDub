"""Router auth: Tài khoản người dùng.

Endpoint (Hợp đồng API, Auth và Tài khoản):
- POST /auth/login (công khai), POST /auth/logout (OptionalUser: 204 kể cả khi phiên hết hạn),
  GET /auth/me (CurrentUser), POST /auth/register (công khai),
  POST /auth/password-reset/request, POST /auth/password-reset/confirm, POST /auth/verify-email (công khai),
  POST /auth/verify-email/resend (CurrentUser).
Đăng nhập dùng app.auth.passwords, app.auth.sessions, app.auth.ratelimit.LoginThrottle, app.auth.attempts.
"""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(tags=["auth"])
