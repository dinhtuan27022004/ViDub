"""Gửi thư của tài khoản (đặt lại mật khẩu): qua máy chủ SMTP thật, hoặc hộp thư thử cục bộ khi chưa cấu hình.

- Có SMTP_HOST (docs/adr/1031): thư gửi qua SMTP (STARTTLS cổng 587, SSL cổng 465 hoặc không mã hoá) bằng một
  luồng nền, nên request trả về ngay và thời gian trả lời không lộ email có tài khoản hay không. Lỗi tạm thời
  (mất kết nối, máy chủ trả 4xx) thử lại tối đa SMTP_MAX_ATTEMPTS lần; vẫn lỗi thì ghi thư vào
  {DUB_DATA_DIR}/mail/failed/ để quản trị gửi tay, log ghi lỗi.
- Không có SMTP_HOST (máy dev, test): mỗi thư là một file .eml (RFC 5322, UTF-8) ghi nguyên tử vào
  {DUB_DATA_DIR}/mail/outbox/; người chạy demo mở file đó để lấy liên kết (ADR 0213).

Log chỉ ghi người nhận, tiêu đề và tên file, không ghi nội dung thư (có token).
"""

from __future__ import annotations

import logging
import secrets
import smtplib
import ssl
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid, parseaddr
from pathlib import Path

from app.core import storage
from app.core.timeutil import utcnow
from app.settings import Settings, get_settings

logger = logging.getLogger(__name__)

# Chờ giữa các lần thử lại SMTP (giây); test đặt về 0.
RETRY_DELAYS_SEC: tuple[float, ...] = (2.0, 10.0)

_executor: ThreadPoolExecutor | None = None
_executor_lock = threading.Lock()
_pending: set[Future[bool]] = set()


def outbox_dir() -> Path:
    return storage.data_dir() / "mail" / "outbox"


def failed_dir() -> Path:
    return storage.data_dir() / "mail" / "failed"


def build_message(to: str, subject: str, body: str, settings: Settings | None = None) -> EmailMessage:
    settings = settings or get_settings()
    sender = settings.MAIL_FROM
    domain = parseaddr(sender)[1].rpartition("@")[2] or "vidub.local"
    message = EmailMessage()
    message["From"] = sender
    message["To"] = to
    message["Subject"] = subject
    message["Date"] = format_datetime(utcnow())
    message["Message-ID"] = make_msgid(domain=domain)
    message.set_content(body, charset="utf-8")
    return message


def _write_eml(directory: Path, message: EmailMessage) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{utcnow().strftime('%Y%m%dT%H%M%S%f')}_{secrets.token_hex(4)}.eml"
    storage.atomic_write_bytes(path, message.as_bytes())
    return path


def _smtp_send(message: EmailMessage, settings: Settings) -> None:
    host = settings.SMTP_HOST
    assert host
    timeout = settings.SMTP_TIMEOUT_SEC
    context = ssl.create_default_context()
    smtp: smtplib.SMTP
    if settings.SMTP_SECURITY == "ssl":
        smtp = smtplib.SMTP_SSL(host, settings.SMTP_PORT, timeout=timeout, context=context)
    else:
        smtp = smtplib.SMTP(host, settings.SMTP_PORT, timeout=timeout)
    with smtp:
        if settings.SMTP_SECURITY == "starttls":
            smtp.starttls(context=context)
        if settings.SMTP_USERNAME:
            password = settings.SMTP_PASSWORD.get_secret_value() if settings.SMTP_PASSWORD else ""
            smtp.login(settings.SMTP_USERNAME, password)
        smtp.send_message(message)


def _is_transient(exc: Exception) -> bool:
    """Lỗi đáng thử lại: mất kết nối, hết giờ, máy chủ trả mã 4xx. Sai mật khẩu, địa chỉ bị từ chối (5xx)
    thì thôi."""
    if isinstance(exc, smtplib.SMTPResponseException):
        return 400 <= exc.smtp_code < 500
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        return all(400 <= code < 500 for code, _ in exc.recipients.values())
    return isinstance(exc, smtplib.SMTPServerDisconnected | smtplib.SMTPConnectError | OSError)


def deliver(message: EmailMessage, settings: Settings | None = None) -> bool:
    """Gửi một thư qua SMTP, thử lại lỗi tạm thời; hết lượt thì ghi vào mail/failed. Trả True khi gửi được."""
    settings = settings or get_settings()
    to, subject = message["To"], message["Subject"]
    attempts = max(1, settings.SMTP_MAX_ATTEMPTS)
    for attempt in range(1, attempts + 1):
        try:
            _smtp_send(message, settings)
        except Exception as exc:  # noqa: BLE001 - mọi lỗi gửi đều ghi log, không làm hỏng request đã xong
            if attempt < attempts and _is_transient(exc):
                logger.warning(
                    "Gửi thư '%s' tới %s lỗi lần %d (%s), thử lại", subject, to, attempt, type(exc).__name__
                )
                time.sleep(RETRY_DELAYS_SEC[min(attempt - 1, len(RETRY_DELAYS_SEC) - 1)])
                continue
            path = _write_eml(failed_dir(), message)
            logger.error(
                "Không gửi được thư '%s' tới %s qua %s:%s (%s: %s); đã lưu %s",
                subject,
                to,
                settings.SMTP_HOST,
                settings.SMTP_PORT,
                type(exc).__name__,
                exc,
                path.name,
            )
            return False
        logger.info("Đã gửi thư '%s' tới %s qua %s", subject, to, settings.SMTP_HOST)
        return True
    return False


def _get_executor() -> ThreadPoolExecutor:
    global _executor
    with _executor_lock:
        if _executor is None:
            _executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="mail")
        return _executor


def wait_pending(timeout: float | None = None) -> None:
    """Chờ các thư đang gửi nền xong (test, tắt tiến trình)."""
    for future in list(_pending):
        future.result(timeout=timeout)


def send_mail(to: str, subject: str, body: str) -> Path | None:
    """Có SMTP_HOST: đưa thư cho luồng nền gửi, trả None. Không có: ghi vào hộp thư cục bộ, trả đường dẫn
    file .eml."""
    settings = get_settings()
    message = build_message(to, subject, body, settings)
    if not settings.SMTP_HOST:
        path = _write_eml(outbox_dir(), message)
        logger.info("Đã ghi thư '%s' tới %s vào hộp thư cục bộ %s", subject, to, path.name)
        return path
    future = _get_executor().submit(deliver, message, settings)
    _pending.add(future)
    future.add_done_callback(_pending.discard)
    return None
