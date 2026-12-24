"""Adapter dịch qua API LLM chuẩn OpenAI (/chat/completions): OpenRouter, xAI hoặc máy chủ tương thích khác.

Dùng chung prompt theo ma trận xưng hô, rút gọn và gợi ý xưng hô của ChatTranslator, nên khâu translate và các
tác vụ lẻ address_suggest, retranslate, shorten chạy y hệt bản Qwen cục bộ, chỉ khác chỗ sinh câu trả lời.
Không cần GPU, chạy ở venv core (chỉ cần httpx). Khoá API đọc từ biến môi trường tên api_key_env
(đặt trong .env). Khoá dự phòng (tuỳ chọn) đọc từ backup_key_env, mặc định là api_key_env + "_BACKUP" (ví dụ
OPENROUTER_API_KEY_BACKUP): khi khoá đang dùng bị nhà cung cấp từ chối (401, 402, 403, hoặc 400 "cannot be
relayed"), adapter chuyển sang khoá dự phòng một lần rồi gửi lại yêu cầu.

Proxy (tuỳ chọn) đọc từ biến môi trường tên proxy_env, mặc định LLM_PROXY, ví dụ
http://user:pass@host:port hoặc socks5://host:port (SOCKS cần gói socksio; venv không có httpx chỉ dùng được
proxy http). Chỉ các lời gọi LLM của adapter này đi qua proxy, phần còn lại của máy giữ nguyên đường mạng.
Dùng khi nhà cung cấp chặn vùng mạng của máy (OpenRouter trả 400 "Request path cannot be relayed" cho lưu
lượng từ châu Á, 25/11/2026).

Cấu hình (configs/pipeline.yaml): adapter llm_api, preset openrouter (mặc định) hoặc xai.

reasoning_tokens (mặc định 0): phần max_tokens chừa thêm cho model có suy luận. Model như gemini-3.8-flash
tính cả phần suy luận vào max_tokens, không chừa thì câu trả lời bị cắt và phải gửi lại, trả tiền hai lần
(docs/adr/1040).

Model qua API có ngữ cảnh lớn nên đọc hiểu kịch bản (docs/adr/1011) trong một lượt tới story_chunk_chars ký tự
(mặc định 60000, đủ cho video 30 phút); dài hơn thì đọc từng phần rồi gộp như bản cục bộ.
"""

from __future__ import annotations

import json
import logging
import os
import random
import time
from typing import Any

from dubcore.core.interfaces import AdapterBase, AdapterError, Stage, StageError
from dubcore.core.registry import register
from dubcore.translate import prompts
from dubcore.translate.llm import ChatTranslator, chat_capabilities

log = logging.getLogger(__name__)

RETRY_STATUS = {408, 409, 425, 429, 500, 502, 503, 504}
# OpenRouter giữ chỗ tiền theo max_tokens của các yêu cầu đang chạy: số dư thấp thì 402 kèm lý do này, chờ
# yêu cầu khác xong là gửi được (docs/adr/1040). Khác 402 hết tiền thật.
IN_FLIGHT_402 = "in_flight_budget_exhausted"
STORY_CHUNK_CHARS = 60000      # ký tự kịch bản mỗi lượt đọc hiểu (docs/adr/1011)
LENGTH_RETRY_CAP = 16384       # trần max_tokens khi gửi lại câu trả lời bị cắt (docs/adr/1024)


def _grown_budget(current: int) -> int | None:
    """Trần token mới khi câu trả lời bị cắt (finish_reason "length"): gấp 4 cộng 1024, tối đa
    LENGTH_RETRY_CAP; đã chạm trần thì None (trả câu trả lời cụt cho bước đọc JSON xử lý)."""
    if current >= LENGTH_RETRY_CAP:
        return None
    return min(LENGTH_RETRY_CAP, current * 4 + 1024)


class _UrllibResponse:
    def __init__(self, status_code: int, body: bytes) -> None:
        self.status_code = int(status_code)
        self._body = body

    @property
    def text(self) -> str:
        return self._body.decode("utf-8", errors="replace")

    def json(self) -> Any:
        return json.loads(self._body.decode("utf-8"))


class _UrllibClient:
    """Thay httpx.Client (chỉ post JSON) bằng thư viện chuẩn, cho venv không có httpx."""

    def __init__(self, base_url: str, headers: dict[str, str], timeout: float,
                 proxy: str | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.headers = dict(headers)
        self.timeout = float(timeout)
        self.proxy = proxy

    def post(self, path: str, json: Any = None) -> _UrllibResponse:   # noqa: A002 (giống httpx)
        import json as _json
        import urllib.error
        import urllib.request

        data = _json.dumps(json, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(self.base_url + path, data=data, headers=self.headers, method="POST")
        proxies = {"http": self.proxy, "https": self.proxy} if self.proxy else None
        handlers = [urllib.request.ProxyHandler(proxies)] if proxies else []
        opener = urllib.request.build_opener(*handlers)
        try:
            with opener.open(req, timeout=self.timeout) as resp:   # noqa: S310 (URL từ cấu hình)
                return _UrllibResponse(resp.status, resp.read())
        except urllib.error.HTTPError as e:
            return _UrllibResponse(e.code, e.read() or b"")

    def close(self) -> None:
        return None


@register(Stage.TRANSLATE, "llm_api", venv="core")
class LLMApiTranslator(ChatTranslator, AdapterBase):
    def __init__(self, model: str, base_url: str = "https://openrouter.ai/api/v1",
                 api_key_env: str = "OPENROUTER_API_KEY", provider: str = "openrouter",
                 batch_lines: int = 20, context_lines: int = 3, temperature: float = 0.3,
                 max_new_tokens: int = 2048, timeout_s: float = 120.0, max_retries: int = 4,
                 extra_body: dict[str, Any] | None = None, headers: dict[str, str] | None = None,
                 story_chunk_chars: int = STORY_CHUNK_CHARS, backup_key_env: str | None = None,
                 proxy_env: str = "LLM_PROXY", reasoning_tokens: int = 0) -> None:
        super().__init__(batch_lines=batch_lines, context_lines=context_lines,
                         temperature=temperature, max_new_tokens=max_new_tokens,
                         story_chunk_chars=story_chunk_chars)
        if not model:
            raise AdapterError("INVALID_ADAPTER_PARAMS", "llm_api cần tên model")
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.api_key_env = api_key_env
        self.backup_key_env = backup_key_env or f"{api_key_env}_BACKUP"
        self._backup_key: str | None = None
        self.proxy_env = proxy_env
        self._using_backup = False
        self.provider = provider
        self.timeout_s = float(timeout_s)
        self.max_retries = max(0, int(max_retries))
        self.reasoning_tokens = max(0, int(reasoning_tokens))
        self.extra_body = dict(extra_body or {})
        self.headers = dict(headers or {})
        self._client: Any = None
        self.capabilities = chat_capabilities(license="API (điều khoản của nhà cung cấp)",
                                              notes=f"{provider}: {model} qua {self.base_url}")

    def load(self) -> None:
        def _load() -> None:
            key = os.environ.get(self.api_key_env, "").strip()
            if not key:
                raise AdapterError("MODEL_LOAD_FAILED", f"thiếu khoá API: đặt {self.api_key_env} trong .env",
                                   missing=[self.api_key_env])
            backup = os.environ.get(self.backup_key_env, "").strip()
            self._backup_key = backup if backup and backup != key else None
            self._using_backup = False
            headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json", **self.headers}
            if self.provider == "openrouter":   # OpenRouter khuyên gửi để thống kê ứng dụng
                headers.setdefault("HTTP-Referer", "https://github.com/dinhtuan27022004/ViDub")
                headers.setdefault("X-Title", "ViDub")
            proxy = os.environ.get(self.proxy_env, "").strip() or None
            try:
                import httpx
            except ImportError:   # venv khác (moss: khâu diarize gọi LLM gán người nói, docs/adr/1017)
                if proxy and not proxy.startswith(("http://", "https://")):
                    raise AdapterError("MODEL_LOAD_FAILED",
                                       f"{self.proxy_env}: venv này chỉ dùng được proxy http",
                                       proxy_env=self.proxy_env) from None
                self._client = _UrllibClient(self.base_url, headers, self.timeout_s, proxy=proxy)
            else:
                self._client = httpx.Client(base_url=self.base_url, headers=headers, timeout=self.timeout_s,
                                            proxy=proxy)
            if proxy:
                log.info("llm_api %s: gọi qua proxy đặt ở %s", self.provider, self.proxy_env)

        self.wrap_load(_load)

    def unload(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None

    @staticmethod
    def _rejects_key(status: int, text: str) -> bool:
        """Nhà cung cấp từ chối khoá hoặc tài khoản (không phải lỗi của yêu cầu): 401, 402 hết tiền, 403, hoặc
        400 "Request path cannot be relayed" của OpenRouter."""
        return status in (401, 402, 403) or (status == 400 and "cannot be relayed" in text)

    def _switch_to_backup(self, status: int) -> bool:
        """Chuyển sang khoá dự phòng (một lần mỗi lần load); không có hoặc đã dùng thì False."""
        if self._backup_key is None or self._using_backup or self._client is None:
            return False
        self._client.headers["Authorization"] = f"Bearer {self._backup_key}"
        self._using_backup = True
        log.warning("%s từ chối khoá %s (HTTP %d), chuyển sang khoá dự phòng %s", self.provider,
                    self.api_key_env, status, self.backup_key_env)
        return True

    def chat(self, messages: list[prompts.Message], *, max_new_tokens: int, temperature: float) -> str:
        if self._client is None:
            raise AdapterError("MODEL_NOT_LOADED", "llm_api chưa load()")
        body = {"model": self.model, "messages": list(messages),
                "max_tokens": int(max_new_tokens) + self.reasoning_tokens,
                "temperature": float(temperature), **self.extra_body}
        last = ""
        attempt = 0
        while attempt <= self.max_retries:
            try:
                r = self._client.post("/chat/completions", json=body)
            except Exception as e:   # lỗi mạng, hết giờ: thử lại
                last = f"{type(e).__name__}: {e}"
            else:
                if r.status_code == 200:
                    data = r.json()
                    if "error" in data:
                        last = str(data["error"])[:300]
                    else:
                        choice = (data.get("choices") or [{}])[0]
                        msg = choice.get("message") or {}
                        grown = _grown_budget(int(body["max_tokens"]))
                        if choice.get("finish_reason") == "length" and grown is not None:
                            # Model có suy luận (reasoning) tiêu hết max_tokens trước khi viết xong
                            # câu trả lời (docs/adr/1024): gửi lại với trần lớn hơn, không tính là một
                            # lần thử.
                            log.warning("%s: câu trả lời bị cắt ở %d token, gửi lại với %d", self.provider,
                                        body["max_tokens"], grown)
                            body = {**body, "max_tokens": grown}
                            continue
                        return str(msg.get("content") or "")
                elif r.status_code == 402 and IN_FLIGHT_402 in r.text:
                    last = f"HTTP 402: {r.text[:300]}"
                elif self._rejects_key(r.status_code, r.text) and self._switch_to_backup(r.status_code):
                    continue                 # gửi lại ngay bằng khoá dự phòng, không tính là một lần thử
                elif r.status_code in (401, 403):
                    raise AdapterError("MODEL_LOAD_FAILED", f"{self.provider} từ chối khoá API "
                                       f"({r.status_code})", status=r.status_code)
                elif r.status_code in RETRY_STATUS:
                    last = f"HTTP {r.status_code}: {r.text[:300]}"
                else:
                    raise StageError("STAGE_FAILED", f"{self.provider} HTTP {r.status_code}: {r.text[:300]}",
                                     adapter_code="TRANSLATION_FAILED", status=r.status_code)
            if attempt < self.max_retries:
                time.sleep(min(30.0, 2.0 ** attempt + random.random()))
            attempt += 1
        raise StageError("STAGE_FAILED",
                         f"{self.provider} không trả lời sau {self.max_retries + 1} lần: {last}",
                         adapter_code="TRANSLATION_FAILED")
