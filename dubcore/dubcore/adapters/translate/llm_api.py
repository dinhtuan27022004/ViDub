"""Adapter dịch qua API LLM chuẩn OpenAI (/chat/completions): OpenRouter, xAI hoặc máy chủ tương thích khác.

Dùng chung prompt theo ma trận xưng hô, rút gọn và gợi ý xưng hô của ChatTranslator, nên khâu translate và các
tác vụ lẻ address_suggest, retranslate, shorten chạy y hệt bản Qwen cục bộ, chỉ khác chỗ sinh câu trả lời.
Không cần GPU, chạy ở venv core (chỉ cần httpx). Khoá API đọc từ biến môi trường tên api_key_env
(đặt trong .env).

Cấu hình (configs/pipeline.yaml): adapter llm_api, preset openrouter (mặc định) hoặc xai.
"""

from __future__ import annotations

import os
import random
import time
from typing import Any

from dubcore.core.interfaces import AdapterBase, AdapterError, Stage, StageError
from dubcore.core.registry import register
from dubcore.translate import prompts
from dubcore.translate.llm import ChatTranslator, chat_capabilities

RETRY_STATUS = {408, 409, 425, 429, 500, 502, 503, 504}


@register(Stage.TRANSLATE, "llm_api", venv="core")
class LLMApiTranslator(ChatTranslator, AdapterBase):
    def __init__(self, model: str, base_url: str = "https://openrouter.ai/api/v1",
                 api_key_env: str = "OPENROUTER_API_KEY", provider: str = "openrouter",
                 batch_lines: int = 20, context_lines: int = 3, temperature: float = 0.3,
                 max_new_tokens: int = 2048, timeout_s: float = 120.0, max_retries: int = 4,
                 extra_body: dict[str, Any] | None = None, headers: dict[str, str] | None = None) -> None:
        super().__init__(batch_lines=batch_lines, context_lines=context_lines,
                         temperature=temperature, max_new_tokens=max_new_tokens)
        if not model:
            raise AdapterError("INVALID_ADAPTER_PARAMS", "llm_api cần tên model")
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.api_key_env = api_key_env
        self.provider = provider
        self.timeout_s = float(timeout_s)
        self.max_retries = max(0, int(max_retries))
        self.extra_body = dict(extra_body or {})
        self.headers = dict(headers or {})
        self._client: Any = None
        self.capabilities = chat_capabilities(license="API (điều khoản của nhà cung cấp)",
                                              notes=f"{provider}: {model} qua {self.base_url}")

    def load(self) -> None:
        def _load() -> None:
            import httpx

            key = os.environ.get(self.api_key_env, "").strip()
            if not key:
                raise AdapterError("MODEL_LOAD_FAILED", f"thiếu khoá API: đặt {self.api_key_env} trong .env",
                                   missing=[self.api_key_env])
            headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json", **self.headers}
            if self.provider == "openrouter":   # OpenRouter khuyên gửi để thống kê ứng dụng
                headers.setdefault("HTTP-Referer", "https://github.com/dinhtuan27022004/ViDub")
                headers.setdefault("X-Title", "ViDub")
            self._client = httpx.Client(base_url=self.base_url, headers=headers, timeout=self.timeout_s)

        self.wrap_load(_load)

    def unload(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None

    def chat(self, messages: list[prompts.Message], *, max_new_tokens: int, temperature: float) -> str:
        if self._client is None:
            raise AdapterError("MODEL_NOT_LOADED", "llm_api chưa load()")
        body = {"model": self.model, "messages": list(messages), "max_tokens": int(max_new_tokens),
                "temperature": float(temperature), **self.extra_body}
        last = ""
        for attempt in range(self.max_retries + 1):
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
                        msg = (data.get("choices") or [{}])[0].get("message") or {}
                        return str(msg.get("content") or "")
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
        raise StageError("STAGE_FAILED",
                         f"{self.provider} không trả lời sau {self.max_retries + 1} lần: {last}",
                         adapter_code="TRANSLATION_FAILED")
