"""Mã TOTP 6 số cho đăng nhập quản trị (F68): tạo secret, mã hoá secret, kiểm mã, mã QR.

- Secret base32 (160 bit) lưu ở users.totp_secret_enc dạng Fernet, khoá dẫn xuất từ SECRET_KEY bằng HKDF;
  đổi SECRET_KEY thì phải đặt lại TOTP cho admin bằng `python -m app.users.totp reset --email ...`.
- Mã 6 số, chu kỳ 30 giây, chấp nhận lệch một chu kỳ (đồng hồ điện thoại lệch); mỗi mã chỉ dùng một lần
  (`verify_code_once` ghi bước thời gian đã dùng vào Redis).
"""

from __future__ import annotations

import base64
import hmac
import io
import re
from datetime import datetime

import pyotp
import qrcode
import redis
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.core.redis import get_redis
from app.core.timeutil import utcnow
from app.settings import get_settings

ISSUER = "Lồng Tiếng Việt"
DIGITS = 6
INTERVAL_SEC = 30
VALID_WINDOW = 1
CODE_RE = re.compile(r"^\d{6}$")
_USED_KEY_PREFIX = "totp:used:"


def generate_secret() -> str:
    """Secret base32 mới (32 ký tự, 160 bit)."""
    return pyotp.random_base32()


def _fernet() -> Fernet:
    key = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=b"vidub-totp-secret",
        info=b"users.totp_secret_enc",
    ).derive(get_settings().secret_key().encode("utf-8"))
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt_secret(secret: str) -> str:
    """Mã hoá secret để lưu vào users.totp_secret_enc."""
    return _fernet().encrypt(secret.encode("ascii")).decode("ascii")


def decrypt_secret(token: str) -> str:
    """Giải mã users.totp_secret_enc; sai khoá hoặc hỏng thì ValueError."""
    try:
        return _fernet().decrypt(token.encode("ascii")).decode("ascii")
    except (InvalidToken, ValueError) as exc:
        raise ValueError("Không giải mã được totp_secret_enc (SECRET_KEY đã đổi?)") from exc


def provisioning_uri(secret: str, email: str) -> str:
    """otpauth://totp/... để ứng dụng xác thực quét."""
    return pyotp.TOTP(secret, digits=DIGITS, interval=INTERVAL_SEC).provisioning_uri(
        name=email, issuer_name=ISSUER
    )


def current_code(secret: str, at: datetime | None = None) -> str:
    """Mã đúng ở thời điểm `at` (mặc định bây giờ); dùng cho test và script kiểm tra."""
    return pyotp.TOTP(secret, digits=DIGITS, interval=INTERVAL_SEC).at(at or utcnow())


def matching_timestep(
    secret: str, code: str, at: datetime | None = None, valid_window: int = VALID_WINDOW
) -> int | None:
    """Bước thời gian (counter) khớp với mã, None nếu sai hoặc hết hạn."""
    if not CODE_RE.fullmatch(code or ""):
        return None
    totp = pyotp.TOTP(secret, digits=DIGITS, interval=INTERVAL_SEC)
    now = at or utcnow()
    current = totp.timecode(now)
    for offset in range(-valid_window, valid_window + 1):
        counter = current + offset
        if counter < 0:
            continue
        if hmac.compare_digest(totp.generate_otp(counter), code):
            return counter
    return None


def verify_code(secret: str, code: str, at: datetime | None = None) -> bool:
    return matching_timestep(secret, code, at) is not None


def verify_code_once(user_id: str, secret: str, code: str, *, client: redis.Redis | None = None) -> bool:
    """Kiểm mã và chặn dùng lại cùng một mã (trong khoảng hiệu lực) cho cùng tài khoản."""
    counter = matching_timestep(secret, code)
    if counter is None:
        return False
    r = client or get_redis()
    key = f"{_USED_KEY_PREFIX}{user_id}:{counter}"
    first_use = r.set(key, "1", nx=True, ex=INTERVAL_SEC * (2 * VALID_WINDOW + 2))
    return bool(first_use)


def qr_ascii(uri: str) -> str:
    """Mã QR dạng chữ để in ra terminal khi tạo tài khoản quản trị."""
    qr = qrcode.QRCode(border=1)
    qr.add_data(uri)
    qr.make(fit=True)
    buffer = io.StringIO()
    qr.print_ascii(out=buffer, invert=True)
    return buffer.getvalue()
