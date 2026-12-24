"""Adapter llm_api (OpenRouter, xAI) với một máy chủ /chat/completions giả trên localhost."""

from __future__ import annotations

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any, Iterator

import pytest

from dubcore.core import registry
from dubcore.core.interfaces import AdapterError, TranslateItem


class FakeAPI:
    def __init__(self) -> None:
        self.queue: list[tuple[int, Any]] = []      # (status, body) trả lần lượt
        self.requests: list[dict[str, Any]] = []
        self.headers: list[dict[str, str]] = []
        self.paths: list[str] = []


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[FakeAPI, str]]:
    fake = FakeAPI()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            fake.requests.append(body)
            fake.headers.append(dict(self.headers))
            fake.paths.append(self.path)
            status, resp = fake.queue.pop(0) if fake.queue else (500, {"error": "hết câu trả lời"})
            data = json.dumps(resp).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_: Any) -> None:
            pass

    srv = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("TEST_LLM_KEY", "sk-test")
    monkeypatch.delenv("LLM_PROXY", raising=False)
    monkeypatch.setattr("time.sleep", lambda _s: None)
    yield fake, f"http://127.0.0.1:{srv.server_port}/v1"
    srv.shutdown()


def reply(text: str) -> tuple[int, dict[str, Any]]:
    return 200, {"choices": [{"message": {"role": "assistant", "content": text}}]}


def make(url: str, **kw: Any) -> Any:
    params = {"model": "test/model", "base_url": url, "api_key_env": "TEST_LLM_KEY", "provider": "openrouter",
              "max_retries": 2, **kw}
    return registry.create("translate", "llm_api", params)


def test_chat_sends_openai_request(api: tuple[FakeAPI, str]) -> None:
    fake, url = api
    fake.queue.append(reply("xin chào"))
    with make(url) as tr:
        out = tr.chat([{"role": "user", "content": "hi"}], max_new_tokens=64, temperature=0.2)
    assert out == "xin chào"
    req = fake.requests[0]
    assert req["model"] == "test/model" and req["max_tokens"] == 64 and req["temperature"] == 0.2
    assert fake.headers[0]["Authorization"] == "Bearer sk-test"
    assert fake.headers[0]["X-Title"] == "ViDub"


def test_retry_on_429_then_success(api: tuple[FakeAPI, str]) -> None:
    fake, url = api
    fake.queue += [(429, {"error": "rate"}), (503, {"error": "busy"}), reply("ổn")]
    with make(url) as tr:
        assert tr.chat([{"role": "user", "content": "x"}], max_new_tokens=8, temperature=0) == "ổn"
    assert len(fake.requests) == 3


def test_gives_up_after_retries(api: tuple[FakeAPI, str]) -> None:
    fake, url = api
    fake.queue += [(500, {})] * 3
    with make(url) as tr, pytest.raises(AdapterError) as e:
        tr.chat([{"role": "user", "content": "x"}], max_new_tokens=8, temperature=0)
    assert e.value.code == "STAGE_FAILED" and e.value.details["adapter_code"] == "TRANSLATION_FAILED"


def test_bad_key_is_load_failure(api: tuple[FakeAPI, str]) -> None:
    fake, url = api
    fake.queue.append((401, {"error": "no auth"}))
    with make(url) as tr, pytest.raises(AdapterError) as e:
        tr.chat([{"role": "user", "content": "x"}], max_new_tokens=8, temperature=0)
    assert e.value.code == "MODEL_LOAD_FAILED"


def test_missing_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NO_SUCH_KEY", raising=False)
    tr = registry.create("translate", "llm_api", {"model": "m", "api_key_env": "NO_SUCH_KEY"})
    with pytest.raises(AdapterError) as e:
        tr.load()
    assert e.value.code == "MODEL_LOAD_FAILED"


def test_translate_batch_through_shared_prompts(api: tuple[FakeAPI, str]) -> None:
    """translate() dùng prompt chung của ChatTranslator; câu trả lời đúng định dạng thì ra đủ câu Việt."""
    fake, url = api

    items = [TranslateItem(id=1, text="Where were you?", max_chars=40, speaker="SPK_0", addressee="SPK_1",
                           address_term="anh", self_term="em"),
             TranslateItem(id=2, text="I was at work.", max_chars=40, speaker="SPK_1", addressee="SPK_0",
                           address_term="em", self_term="anh")]
    answer = json.dumps({"1": "Anh đã ở đâu vậy?", "2": "Anh ở chỗ làm."}, ensure_ascii=False)
    fake.queue += [reply(answer)] * 4
    with make(url) as tr:
        out = tr.translate(items, "en", [])
    assert out == ["Anh đã ở đâu vậy?", "Anh ở chỗ làm."]
    assert "anh" in json.dumps(fake.requests[0]["messages"], ensure_ascii=False)


def test_switches_to_backup_key_when_primary_rejected(api: tuple[FakeAPI, str],
                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    """Khoá chính bị từ chối (OpenRouter 400 "cannot be relayed"): gửi lại ngay bằng TEST_LLM_KEY_BACKUP."""
    fake, url = api
    monkeypatch.setenv("TEST_LLM_KEY_BACKUP", "sk-backup")
    fake.queue += [(400, {"error": {"message": "Request path cannot be relayed", "code": 400}}), reply("ổn")]
    with make(url) as tr:
        out = tr.chat([{"role": "user", "content": "hi"}], max_new_tokens=8, temperature=0.0)
    assert out == "ổn"
    assert [h["Authorization"] for h in fake.headers] == ["Bearer sk-test", "Bearer sk-backup"]


def test_backup_key_used_once_then_error(api: tuple[FakeAPI, str], monkeypatch: pytest.MonkeyPatch) -> None:
    """Khoá dự phòng cũng bị từ chối: báo lỗi, không lặp vô hạn; không có khoá dự phòng thì 401 báo ngay."""
    fake, url = api
    monkeypatch.setenv("TEST_LLM_KEY_BACKUP", "sk-backup")
    fake.queue += [(401, {"error": "bad key"}), (401, {"error": "bad key"})]
    with make(url) as tr, pytest.raises(AdapterError):
        tr.chat([{"role": "user", "content": "hi"}], max_new_tokens=8, temperature=0.0)
    assert len(fake.requests) == 2
    monkeypatch.delenv("TEST_LLM_KEY_BACKUP")
    fake.requests.clear()
    fake.queue += [(401, {"error": "bad key"})]
    with make(url) as tr, pytest.raises(AdapterError):
        tr.chat([{"role": "user", "content": "hi"}], max_new_tokens=8, temperature=0.0)
    assert len(fake.requests) == 1


@pytest.mark.parametrize("client", ["httpx", "urllib"])
def test_calls_go_through_llm_proxy(api: tuple[FakeAPI, str], monkeypatch: pytest.MonkeyPatch,
                                    client: str) -> None:
    """LLM_PROXY đặt thì lời gọi đi qua proxy (máy chủ giả đóng vai proxy http, nhận URL tuyệt đối)."""
    fake, url = api
    if client == "urllib":
        monkeypatch.setitem(sys.modules, "httpx", None)
    monkeypatch.setenv("LLM_PROXY", url.removesuffix("/v1"))
    fake.queue.append(reply("ổn"))
    with make("http://llm.invalid/v1") as tr:
        out = tr.chat([{"role": "user", "content": "hi"}], max_new_tokens=8, temperature=0.0)
    assert out == "ổn"
    assert fake.paths == ["http://llm.invalid/v1/chat/completions"]


def test_socks_proxy_needs_httpx(api: tuple[FakeAPI, str], monkeypatch: pytest.MonkeyPatch) -> None:
    """Venv không có httpx (moss) chỉ dùng được proxy http: báo lỗi rõ thay vì gọi thẳng."""
    _, url = api
    monkeypatch.setitem(sys.modules, "httpx", None)
    monkeypatch.setenv("LLM_PROXY", "socks5://127.0.0.1:1")
    with pytest.raises(AdapterError), make(url):
        pass


def test_length_cut_resends_with_bigger_budget(api: tuple[FakeAPI, str]) -> None:
    """Model suy luận tiêu hết max_tokens (finish_reason "length"): gửi lại với trần lớn hơn (ADR 1024)."""
    fake, url = api
    cut = (200, {"choices": [{"message": {"content": '```json {"1":'}, "finish_reason": "length"}]})
    fake.queue += [cut, reply('{"1": "Đủ rồi."}')]
    with make(url) as tr:
        out = tr.chat([{"role": "user", "content": "x"}], max_new_tokens=64, temperature=0)
    assert out == '{"1": "Đủ rồi."}'
    assert [r["max_tokens"] for r in fake.requests] == [64, 64 * 4 + 1024]


def test_length_cut_at_cap_returns_as_is(api: tuple[FakeAPI, str]) -> None:
    from dubcore.adapters.translate.llm_api import LENGTH_RETRY_CAP

    fake, url = api
    fake.queue.append((200, {"choices": [{"message": {"content": "cụt"}, "finish_reason": "length"}]}))
    with make(url) as tr:
        assert tr.chat([{"role": "user", "content": "x"}], max_new_tokens=LENGTH_RETRY_CAP,
                       temperature=0) == "cụt"
    assert len(fake.requests) == 1


def test_reasoning_tokens_added_to_budget(api: tuple[FakeAPI, str]) -> None:
    """reasoning_tokens chừa chỗ cho phần suy luận, câu trả lời không bị cắt rồi gửi lại (ADR 1040)."""
    fake, url = api
    fake.queue.append(reply("ok"))
    with make(url, reasoning_tokens=4096) as tr:
        tr.chat([{"role": "user", "content": "hi"}], max_new_tokens=64, temperature=0.2)
    assert fake.requests[0]["max_tokens"] == 64 + 4096


def test_in_flight_402_is_retried_not_fatal(api: tuple[FakeAPI, str],
                                            monkeypatch: pytest.MonkeyPatch) -> None:
    """402 vì tiền đang giữ chỗ cho yêu cầu khác: chờ rồi gửi lại, không đổi khoá (ADR 1040)."""
    monkeypatch.setenv("TEST_LLM_KEY_BACKUP", "sk-backup")
    fake, url = api
    body = {"error": {"code": 402, "metadata": {"reason": "in_flight_budget_exhausted"}}}
    fake.queue += [(402, body), reply("ok")]
    with make(url) as tr:
        assert tr.chat([{"role": "user", "content": "hi"}], max_new_tokens=64, temperature=0.2) == "ok"
    assert [h["Authorization"] for h in fake.headers] == ["Bearer sk-test", "Bearer sk-test"]
