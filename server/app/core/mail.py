"""Gửi thư bằng hộp thư thử cục bộ (Ngoài phạm vi phiên bản 1: không gửi email thật ra Internet).

Mỗi thư là một file .eml (RFC 5322, UTF-8) ghi nguyên tử vào {DUB_DATA_DIR}/mail/outbox/; người chạy demo mở
file đó (hoặc `ls -t data/mail/outbox | head`) để lấy liên kết. Log chỉ ghi người nhận, tiêu đề và tên file,
không ghi nội dung thư (có token). ADR 0213.
"""

from __future__ import annotations

import logging
import secrets
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid
from pathlib import Path

from app.core import storage
from app.core.timeutil import utcnow

logger = logging.getLogger(__name__)

MAIL_FROM = "ViDub <no-reply@vidub.local>"


def outbox_dir() -> Path:
    return storage.data_dir() / "mail" / "outbox"


def send_mail(to: str, subject: str, body: str) -> Path:
    """Ghi thư vào hộp thư cục bộ; trả đường dẫn file .eml."""
    now = utcnow()
    message = EmailMessage()
    message["From"] = MAIL_FROM
    message["To"] = to
    message["Subject"] = subject
    message["Date"] = format_datetime(now)
    message["Message-ID"] = make_msgid(domain="vidub.local")
    message.set_content(body, charset="utf-8")
    directory = outbox_dir()
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{now.strftime('%Y%m%dT%H%M%S%f')}_{secrets.token_hex(4)}.eml"
    storage.atomic_write_bytes(path, message.as_bytes())
    logger.info("Đã ghi thư '%s' tới %s vào hộp thư cục bộ %s", subject, to, path.name)
    return path
