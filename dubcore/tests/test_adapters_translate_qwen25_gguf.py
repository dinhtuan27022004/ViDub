"""Adapter translate.qwen25_gguf (Qwen2.5 GGUF qua llama-cpp-python).

Phần không cần model chạy ở venv core với module llama_cpp giả. Phần model thật (@pytest.mark.model) chạy
trong venv gguf bằng tiến trình con, trên CPU (n_gpu_layers=0) với Qwen2.5-0.5B-Instruct GGUF Q4_K_M (bản 7B
tách đôi chưa tải; docs/adr/0721).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import types
from pathlib import Path
from typing import Any, Callable

import pytest

from dubcore.core import registry
from dubcore.core.interfaces import AdapterError, AddressSuggester, StageError, Translator, stage_error

SPLIT = "/data/models/qwen2.5-7b-instruct-gguf/qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf"


def make(**kw: Any) -> Any:
    return registry.create("translate", "qwen25_gguf", {"model_path": SPLIT, **kw})


def _gguf(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"GGUF" + b"\x00" * 60)
    return path


class FakeLlama:
    instances: list[FakeLlama] = []

    def __init__(self, **kw: Any) -> None:
        self.kw = kw
        self.metadata = {"tokenizer.chat_template": "{{ chatml }}"}
        self.requests: list[dict[str, Any]] = []
        self.closed = False
        self.reply: Any = "Xin chào."
        FakeLlama.instances.append(self)

    def create_chat_completion(self, **kw: Any) -> dict[str, Any]:
        self.requests.append(kw)
        if isinstance(self.reply, Exception):
            raise self.reply
        return {"choices": [{"message": {"role": "assistant", "content": self.reply}}]}

    def reset(self) -> None:
        self.resets = getattr(self, "resets", 0) + 1

    def close(self) -> None:
        self.closed = True


@pytest.fixture
def fake_llama(monkeypatch: pytest.MonkeyPatch) -> type[FakeLlama]:
    FakeLlama.instances = []
    mod = types.ModuleType("llama_cpp")
    mod.Llama = FakeLlama                                # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "llama_cpp", mod)
    return FakeLlama


# ---- tham số, capabilities, file ----

def test_registered_in_gguf_venv_with_suggester_protocol() -> None:
    assert registry.get_spec("translate", "qwen25_gguf").venv == "gguf"
    tr = make()
    assert isinstance(tr, Translator) and isinstance(tr, AddressSuggester)
    caps = tr.capabilities
    assert caps.uses_context and caps.respects_max_chars and caps.uses_address
    assert not caps.needs_gpu and caps.vram_gb == 6.0          # dùng GPU khi có, chạy được trên CPU
    assert make(n_gpu_layers=0).capabilities.vram_gb == 0.0


@pytest.mark.parametrize("bad", [{"n_ctx": 128}, {"top_p": 1.5}, {"n_threads": 0}, {"model_path": ""},
                                 {"device": "cuda"}])
def test_bad_params_are_invalid_adapter_params(bad: dict[str, Any]) -> None:
    with pytest.raises(AdapterError) as ei:
        make(**bad)
    assert ei.value.code == "INVALID_ADAPTER_PARAMS"


def test_oom_fallback_of_qwen25_hf_resolves_to_gguf(pipeline_cfg: dict[str, Any]) -> None:
    st = registry.resolve_stage(pipeline_cfg, "translate", "gpu12", 1, "qwen25_hf")
    assert st["adapter"] == "qwen25_gguf"
    tr = registry.create_from_config("translate", st)
    assert tr.model_path == SPLIT and tr.n_gpu_layers == -1 and tr.n_ctx == 8192


def test_split_parts() -> None:
    from dubcore.adapters.translate.qwen25_gguf import split_parts

    parts = split_parts(Path(SPLIT))
    assert [p.name for p in parts] == ["qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf",
                                       "qwen2.5-7b-instruct-q4_k_m-00002-of-00002.gguf"]
    assert split_parts(Path("/m/a.gguf")) == [Path("/m/a.gguf")]


def test_missing_second_part_is_model_load_failed(tmp_path: Path, fake_llama: type[FakeLlama]) -> None:
    first = _gguf(tmp_path / "m-00001-of-00002.gguf")
    tr = make(model_path=str(first))
    with pytest.raises(AdapterError) as ei:
        tr.load()
    assert ei.value.code == "MODEL_LOAD_FAILED" and "00002-of-00002" in str(ei.value)
    assert fake_llama.instances == []
    assert stage_error("translate", ei.value)[1] == 11


def test_not_gguf_is_model_load_failed(tmp_path: Path, fake_llama: type[FakeLlama]) -> None:
    bad = tmp_path / "rac.gguf"
    bad.write_bytes(b"khong phai gguf")
    with pytest.raises(AdapterError) as ei:
        make(model_path=str(bad)).load()
    assert ei.value.code == "MODEL_LOAD_FAILED"


def test_load_passes_local_path_and_params(tmp_path: Path, fake_llama: type[FakeLlama]) -> None:
    first = _gguf(tmp_path / "m-00001-of-00002.gguf")
    _gguf(tmp_path / "m-00002-of-00002.gguf")
    tr = make(model_path=str(first), n_gpu_layers=0, n_ctx=4096, n_threads=3, seed=5)
    tr.load()
    tr.load()                                             # nạp lần hai không tạo Llama mới
    assert len(fake_llama.instances) == 1
    kw = fake_llama.instances[0].kw
    assert kw["model_path"] == str(first) and kw["n_gpu_layers"] == 0 and kw["n_ctx"] == 4096
    assert kw["n_threads"] == 3 and kw["seed"] == 5 and kw["verbose"] is False
    assert "chat_format" not in kw                        # dùng chat template Jinja trong metadata GGUF
    tr.unload()
    tr.unload()
    assert fake_llama.instances[0].closed and tr._llm is None


def test_chat_template_required(tmp_path: Path, fake_llama: type[FakeLlama],
                                monkeypatch: pytest.MonkeyPatch) -> None:
    path = _gguf(tmp_path / "base.gguf")
    orig = FakeLlama.__init__

    def no_template(self: FakeLlama, **kw: Any) -> None:
        orig(self, **kw)
        self.metadata = {}

    monkeypatch.setattr(FakeLlama, "__init__", no_template)
    with pytest.raises(AdapterError) as ei:
        make(model_path=str(path)).load()
    assert ei.value.code == "MODEL_LOAD_FAILED" and "chat template" in str(ei.value)


def test_chat_sends_sampling_params(tmp_path: Path, fake_llama: type[FakeLlama]) -> None:
    tr = make(model_path=str(_gguf(tmp_path / "a.gguf")))
    with tr:
        llm = fake_llama.instances[0]
        llm.reply = "  Cảm ơn anh.\n"
        out = tr.chat([{"role": "user", "content": "Thank you."}], max_new_tokens=77, temperature=0.3)
    assert out == "Cảm ơn anh."
    req = llm.requests[0]
    assert req["messages"] == [{"role": "user", "content": "Thank you."}] and req["max_tokens"] == 77
    assert req["temperature"] == 0.3 and req["top_p"] == 0.8 and req["top_k"] == 20
    assert req["repeat_penalty"] == 1.05 and req["seed"] == 1234
    assert llm.resets == 1, "mỗi lần chat đánh giá lại cả prompt (tái lập được)"


def test_context_overflow_is_stage_failed(tmp_path: Path, fake_llama: type[FakeLlama]) -> None:
    tr = make(model_path=str(_gguf(tmp_path / "a.gguf")))
    tr.load()
    fake_llama.instances[0].reply = ValueError("Requested tokens (9000) exceed context window of 8192")
    with pytest.raises(StageError) as ei:
        tr.chat([{"role": "user", "content": "x"}], max_new_tokens=8, temperature=0.3)
    error, _ = stage_error("translate", ei.value)
    assert error["code"] == "STAGE_FAILED" and error["details"]["adapter_code"] == "CONTEXT_OVERFLOW"


def test_chat_before_load_is_model_not_loaded() -> None:
    with pytest.raises(AdapterError) as ei:
        make().chat([{"role": "user", "content": "x"}], max_new_tokens=8, temperature=0.3)
    assert ei.value.code == "MODEL_NOT_LOADED"


# ---- model thật (venv gguf, CPU) ----

_REAL = r"""
import json, sys
from dubcore.core import registry
from dubcore.core.interfaces import TranslateItem
from dubcore.translate.api import TranslateContext
tr = registry.create("translate", "qwen25_gguf", json.loads(sys.argv[1]))
tr.load()
items = [TranslateItem(id=1, text="Thank you very much.", max_chars=30),
         TranslateItem(id=2, text="Good night.", max_chars=30)]
out = tr.translate(items, "en", [], context=TranslateContext())
again = tr.translate(items, "en", [], context=TranslateContext())
tr.unload()
print(json.dumps({"out": out, "again": again}, ensure_ascii=False))
"""


@pytest.mark.model
@pytest.mark.timeout(960)          # máy dev bận: nạp model CPU có thể quá 300 s mặc định
def test_real_gguf_translates_on_cpu(require_venv: Callable[[str], Path],
                                     require_model: Callable[[str], Path]) -> None:
    python = require_venv("gguf")
    model = require_model("qwen2.5-0.5b-instruct-gguf/qwen2.5-0.5b-instruct-q4_k_m.gguf")
    env = {**os.environ, "CUDA_VISIBLE_DEVICES": ""}
    params = {"model_path": str(model), "n_gpu_layers": 0, "n_ctx": 4096, "n_threads": 4,
              "max_new_tokens": 256}
    proc = subprocess.run([str(python), "-c", _REAL, json.dumps(params)], capture_output=True, text=True,
                          env=env, timeout=900, check=False)
    assert proc.returncode == 0, proc.stderr[-3000:]
    res = json.loads(proc.stdout.strip().splitlines()[-1])
    assert len(res["out"]) == 2 and all(v.strip() for v in res["out"])
    assert res["out"] == res["again"], "cùng seed phải ra cùng bản dịch"
