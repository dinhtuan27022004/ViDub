"""Gửi thư qua SMTP thật hoặc hộp thư thử cục bộ (app.core.mail, docs/adr/1031)."""

from __future__ import annotations

import email
import smtplib
import socketserver
import threading
from collections.abc import Callable, Iterator
from email.message import EmailMessage, Message
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core import mail
from app.routers import auth as auth_router
from app.settings import get_settings
from tests.conftest import Account

REQUEST = "/api/v1/auth/password-reset/request"


class _SmtpHandler(socketserver.StreamRequestHandler):
    """Máy chủ SMTP tối thiểu (không mã hoá, không đăng nhập) để thử đúng giao thức smtplib nói."""

    def _reply(self, line: str) -> None:
        self.wfile.write(f"{line}\r\n".encode())

    def handle(self) -> None:
        server: _SmtpServer = self.server  # type: ignore[assignment]
        self._reply("220 test ESMTP")
        rcpt: list[str] = []
        while True:
            raw = self.rfile.readline()
            if not raw:
                return
            command = raw.decode().strip()
            verb = command.split(" ", 1)[0].upper()
            if verb in {"EHLO", "HELO"}:
                self._reply("250-test")
                self._reply("250 8BITMIME")
            elif verb == "MAIL":
                rcpt = []
                self._reply("250 OK")
            elif verb == "RCPT":
                rcpt.append(command.split(":", 1)[1].strip().strip("<>"))
                self._reply("250 OK")
            elif verb == "DATA":
                self._reply("354 End data with <CR><LF>.<CR><LF>")
                lines: list[bytes] = []
                while (line := self.rfile.readline()) not in {b".\r\n", b""}:
                    lines.append(line[1:] if line.startswith(b"..") else line)
                server.received.append((rcpt, email.message_from_bytes(b"".join(lines))))
                self._reply("250 OK queued")
            elif verb == "QUIT":
                self._reply("221 Bye")
                return
            else:
                self._reply("250 OK")


class _SmtpServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), _SmtpHandler)
        self.received: list[tuple[list[str], Message]] = []


@pytest.fixture
def smtp_server(monkeypatch: pytest.MonkeyPatch) -> Iterator[_SmtpServer]:
    server = _SmtpServer()
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setenv("SMTP_HOST", "127.0.0.1")
    monkeypatch.setenv("SMTP_PORT", str(server.server_address[1]))
    monkeypatch.setenv("SMTP_SECURITY", "none")
    monkeypatch.setenv("MAIL_FROM", "ViDub <thu@vidub.example>")
    get_settings.cache_clear()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture(autouse=True)
def _fast(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mail, "RETRY_DELAYS_SEC", (0.0,))
    monkeypatch.setattr(auth_router, "_sleep", lambda seconds: None)


class _FakeSmtp:
    """Thay smtplib.SMTP/SMTP_SSL: ghi lại lời gọi, lỗi theo kịch bản `failures`."""

    calls: list[tuple[str, Any]] = []
    failures: list[Exception] = []

    def __init__(self, host: str, port: int, timeout: float, context: Any = None) -> None:
        self.calls.append(("connect", (type(self).__name__, host, port, context is not None)))

    def __enter__(self) -> _FakeSmtp:
        return self

    def __exit__(self, *exc: object) -> None:
        self.calls.append(("quit", None))

    def starttls(self, context: Any = None) -> None:
        self.calls.append(("starttls", context is not None))

    def login(self, user: str, password: str) -> None:
        self.calls.append(("login", (user, password)))

    def send_message(self, message: EmailMessage) -> None:
        if self.failures:
            raise self.failures.pop(0)
        self.calls.append(("send", message))


class _FakeSsl(_FakeSmtp):
    pass


@pytest.fixture
def fake_smtp(monkeypatch: pytest.MonkeyPatch) -> type[_FakeSmtp]:
    _FakeSmtp.calls = []
    _FakeSmtp.failures = []
    monkeypatch.setattr(mail.smtplib, "SMTP", _FakeSmtp)
    monkeypatch.setattr(mail.smtplib, "SMTP_SSL", _FakeSsl)
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_USERNAME", "vidub@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "mat-khau-ung-dung")
    monkeypatch.setenv("MAIL_FROM", "ViDub <vidub@example.com>")
    get_settings.cache_clear()
    return _FakeSmtp


def _eml(directory: Path) -> list[Path]:
    return sorted(directory.glob("*.eml")) if directory.is_dir() else []


def test_without_smtp_writes_local_outbox() -> None:
    path = mail.send_mail("a@example.com", "Tiêu đề", "Nội dung")
    assert path is not None and path.parent == mail.outbox_dir()
    message = email.message_from_bytes(path.read_bytes())
    assert message["From"] == "ViDub <no-reply@vidub.local>" and message["To"] == "a@example.com"


def test_reset_mail_goes_through_real_smtp(
    client: TestClient,
    make_user: Callable[..., Account],
    smtp_server: _SmtpServer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://vidub.example.com/")
    get_settings.cache_clear()
    make_user("minhanh@example.com", display_name="Minh Anh")
    response = client.post(REQUEST, json={"email": "minhanh@example.com"})
    assert response.status_code == 202
    mail.wait_pending(timeout=10)

    ((rcpt, message),) = smtp_server.received
    assert rcpt == ["minhanh@example.com"]
    assert message["From"] == "ViDub <thu@vidub.example>"
    assert message["Message-ID"].endswith("@vidub.example>")
    body = message.get_payload(decode=True)
    assert isinstance(body, bytes)
    text = body.decode("utf-8")
    assert "Chào Minh Anh" in text
    assert "https://vidub.example.com/login?reset=" in text
    assert _eml(mail.outbox_dir()) == [] and _eml(mail.failed_dir()) == []


def test_unknown_email_sends_nothing(client: TestClient, smtp_server: _SmtpServer) -> None:
    assert client.post(REQUEST, json={"email": "khong-co@example.com"}).status_code == 202
    mail.wait_pending(timeout=10)
    assert smtp_server.received == []


def test_starttls_login_and_send(fake_smtp: type[_FakeSmtp]) -> None:
    assert mail.send_mail("b@example.com", "Tiêu đề", "Nội dung") is None
    mail.wait_pending(timeout=10)
    kinds = [kind for kind, _ in fake_smtp.calls]
    assert kinds == ["connect", "starttls", "login", "send", "quit"]
    assert fake_smtp.calls[0][1] == ("_FakeSmtp", "smtp.example.com", 587, False)
    assert fake_smtp.calls[2][1] == ("vidub@example.com", "mat-khau-ung-dung")
    assert _eml(mail.outbox_dir()) == []


def test_ssl_port_465(fake_smtp: type[_FakeSmtp], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SMTP_SECURITY", "ssl")
    monkeypatch.setenv("SMTP_PORT", "465")
    get_settings.cache_clear()
    mail.send_mail("b@example.com", "Tiêu đề", "Nội dung")
    mail.wait_pending(timeout=10)
    assert fake_smtp.calls[0][1] == ("_FakeSsl", "smtp.example.com", 465, True)
    assert "starttls" not in [kind for kind, _ in fake_smtp.calls]


def test_transient_error_is_retried(fake_smtp: type[_FakeSmtp]) -> None:
    fake_smtp.failures = [smtplib.SMTPServerDisconnected("mất kết nối"), smtplib.SMTPDataError(451, b"sau")]
    mail.send_mail("b@example.com", "Tiêu đề", "Nội dung")
    mail.wait_pending(timeout=10)
    assert [kind for kind, _ in fake_smtp.calls].count("send") == 1
    assert _eml(mail.failed_dir()) == []


def test_permanent_error_saves_failed_copy(fake_smtp: type[_FakeSmtp]) -> None:
    fake_smtp.failures = [smtplib.SMTPAuthenticationError(535, b"bad credentials")]
    mail.send_mail("b@example.com", "Tiêu đề", "Nội dung")
    mail.wait_pending(timeout=10)
    assert [kind for kind, _ in fake_smtp.calls].count("connect") == 1  # sai mật khẩu: không thử lại
    (saved,) = _eml(mail.failed_dir())
    assert email.message_from_bytes(saved.read_bytes())["To"] == "b@example.com"
    assert _eml(mail.outbox_dir()) == []


def test_gives_up_after_max_attempts(fake_smtp: type[_FakeSmtp]) -> None:
    fake_smtp.failures = [ConnectionRefusedError("từ chối")] * 3
    mail.send_mail("b@example.com", "Tiêu đề", "Nội dung")
    mail.wait_pending(timeout=10)
    assert [kind for kind, _ in fake_smtp.calls].count("connect") == 3
    assert len(_eml(mail.failed_dir())) == 1
