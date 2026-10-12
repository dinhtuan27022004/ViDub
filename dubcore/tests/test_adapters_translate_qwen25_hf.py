"""Adapter translate.qwen25_hf (Qwen2.5 qua transformers, NF4 bitsandbytes).

Phần không cần model chạy ở venv core với tokenizer và model giả (torch giả trong sys.modules). Phần model
thật (@pytest.mark.model) chạy trong venv llm bằng tiến trình con, trên CPU với Qwen2.5-0.5B-Instruct (bản 7B
chưa tải; docs/adr/0720) và tự bỏ qua khi thiếu venv hoặc model.
"""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
import sys
import types
from pathlib import Path
from typing import Any, Callable

import pytest

from dubcore.core import registry
from dubcore.core.interfaces import AdapterError, AddressSuggester, TranslateItem, Translator, stage_error
from dubcore.translate.api import TranslateContext

MODEL = "/data/models/Qwen2.5-7B-Instruct"


def make(**kw: Any) -> Any:
    return registry.create("translate", "qwen25_hf", {"model": MODEL, **kw})


# ---- tham số, capabilities ----

def test_registered_in_llm_venv_with_suggester_protocol() -> None:
    spec = registry.get_spec("translate", "qwen25_hf")
    assert spec.venv == "llm"
    tr = make()
    assert isinstance(tr, Translator) and isinstance(tr, AddressSuggester)
    caps = tr.capabilities
    assert caps.languages == frozenset({"en", "zh"}) and caps.target_languages == frozenset({"vi"})
    assert caps.uses_context and caps.respects_max_chars and caps.uses_address
    assert caps.needs_gpu and caps.vram_gb == 6.0 and "Apache-2.0" in caps.license


def test_cpu_device_declares_no_gpu() -> None:
    caps = make(device="cpu").capabilities
    assert not caps.needs_gpu and caps.vram_gb == 0.0


@pytest.mark.parametrize("bad", [{"quant": "fp4"}, {"device": "tpu"}, {"dtype": "int4"}, {"top_p": 0.0},
                                 {"model": ""}, {"cpu_threads": 0}, {"khong_co": 1}])
def test_bad_params_are_invalid_adapter_params(bad: dict[str, Any]) -> None:
    with pytest.raises(AdapterError) as ei:
        make(**bad)
    assert ei.value.code == "INVALID_ADAPTER_PARAMS"


def test_yaml_blocks_create_adapter(pipeline_cfg: dict[str, Any]) -> None:
    st = registry.resolve_stage(pipeline_cfg, "translate", "gpu12", 0, "qwen25_hf")
    assert st["adapter"] == "qwen25_hf"
    tr = registry.create_from_config("translate", st)
    assert tr.model == "/data/models/Qwen2.5-7B-Instruct" and tr.quant == "nf4"
    assert (tr.batch_lines, tr.context_lines, tr.temperature, tr.max_new_tokens) == (20, 3, 0.3, 1024)


def test_load_missing_model_is_model_load_failed(tmp_path: Path) -> None:
    tr = make(model=str(tmp_path / "khong_co"))
    with pytest.raises(AdapterError) as ei:
        tr.load()
    assert ei.value.code == "MODEL_LOAD_FAILED"
    error, code = stage_error("translate", ei.value)
    assert (error["code"], code) == ("MODEL_LOAD_FAILED", 11)


def test_chat_before_load_is_model_not_loaded() -> None:
    with pytest.raises(AdapterError) as ei:
        make().chat([{"role": "user", "content": "x"}], max_new_tokens=8, temperature=0.3)
    assert ei.value.code == "MODEL_NOT_LOADED"


# ---- chat() với tokenizer và model giả ----

class FakeTensor:
    def __init__(self, rows: list[list[int]]) -> None:
        self.rows = rows
        self.shape = (len(rows), len(rows[0]))

    def __getitem__(self, i: int) -> list[int]:
        return self.rows[i]

    def to(self, _device: Any) -> FakeTensor:
        return self


class FakeEncoding(dict):  # type: ignore[type-arg]
    def to(self, _device: Any) -> FakeEncoding:
        return self


class FakeTok:
    pad_token_id = None
    eos_token_id = 7
    chat_template = "chatml"

    def __init__(self) -> None:
        self.templated: list[Any] = []

    def apply_chat_template(self, messages: list[dict[str, str]], tokenize: bool,
                            add_generation_prompt: bool) -> str:
        assert tokenize is False and add_generation_prompt is True
        self.templated.append(messages)
        return "|".join(m["content"] for m in messages)

    def __call__(self, text: str, return_tensors: str) -> FakeEncoding:
        return FakeEncoding(input_ids=FakeTensor([[1, 2, 3]]))

    def decode(self, ids: list[int], skip_special_tokens: bool) -> str:
        assert skip_special_tokens
        return " " + "".join(chr(ord("a") + i) for i in ids) + "\n"


class FakeModel:
    device = "cpu"

    def __init__(self, new: list[int]) -> None:
        self.new = new
        self.calls: list[dict[str, Any]] = []

    def generate(self, **kw: Any) -> list[list[int]]:
        self.calls.append(kw)
        return [kw["input_ids"][0] + self.new]


@pytest.fixture
def fake_torch(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    seeds: list[int] = []
    mod = types.ModuleType("torch")
    mod.manual_seed = seeds.append                       # type: ignore[attr-defined]
    mod.inference_mode = contextlib.nullcontext          # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "torch", mod)
    return seeds


def _loaded(tr: Any, new: list[int]) -> tuple[FakeTok, FakeModel]:
    tok, model = FakeTok(), FakeModel(new)
    tr._tok, tr._model = tok, model
    return tok, model


def test_chat_uses_template_decodes_only_new_tokens_and_seeds(fake_torch: list[int]) -> None:
    tr = make(seed=99)
    tok, model = _loaded(tr, [0, 1, 2])
    out = tr.chat([{"role": "system", "content": "s"}, {"role": "user", "content": "u"}], max_new_tokens=50,
                  temperature=0.3)
    assert out == "abc"                                  # bỏ 3 token prompt, cắt khoảng trắng
    assert tok.templated[0][0] == {"role": "system", "content": "s"}
    kw = model.calls[0]
    assert kw["max_new_tokens"] == 50 and kw["do_sample"] is True and kw["temperature"] == 0.3
    assert kw["top_p"] == 0.8 and kw["top_k"] == 20 and kw["repetition_penalty"] == 1.05
    assert kw["pad_token_id"] == 7 and fake_torch == [99]


def test_chat_temperature_zero_is_greedy(fake_torch: list[int]) -> None:
    tr = make(seed=None)
    _, model = _loaded(tr, [4])
    assert tr.chat([{"role": "user", "content": "u"}], max_new_tokens=8, temperature=0.0) == "e"
    kw = model.calls[0]
    assert kw["do_sample"] is False and kw["temperature"] is None and kw["top_p"] is None
    assert fake_torch == []


def test_translate_through_chat_translator(fake_torch: list[int], monkeypatch: pytest.MonkeyPatch) -> None:
    """translate() của ChatTranslator gọi chat() của adapter và đọc JSON trả về."""
    tr = make()
    _loaded(tr, [])
    replies = iter(['{"1": "Xin chào.", "2": "Tạm biệt."}'])
    monkeypatch.setattr(tr, "chat", lambda messages, **kw: next(replies))
    items = [TranslateItem(id=1, text="Hello.", max_chars=20), TranslateItem(id=2, text="Bye.", max_chars=20)]
    assert tr.translate(items, "en", [], context=TranslateContext()) == ["Xin chào.", "Tạm biệt."]
    with pytest.raises(AdapterError) as ei:
        tr.translate(items, "fr", [], context=TranslateContext())
    assert ei.value.code == "LANGUAGE_NOT_SUPPORTED"


def test_unload_drops_model() -> None:
    tr = make()
    tr._tok, tr._model = object(), object()
    tr.unload()
    tr.unload()
    assert tr._model is None and tr._tok is None


# ---- load() với torch và transformers giả ----

@pytest.fixture
def fake_hf(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> types.SimpleNamespace:
    """torch và transformers giả ghi lại tham số nạp; rec.cuda bật/tắt GPU, rec.chat_template là chat template
    của tokenizer."""
    rec = types.SimpleNamespace(cuda=True, chat_template="chatml", threads=[], tok=None, model=None, bnb=None)
    torch = types.ModuleType("torch")
    torch.float16, torch.bfloat16, torch.float32 = "float16", "bfloat16", "float32"   # type: ignore[attr-defined]
    torch.cuda = types.SimpleNamespace(is_available=lambda: rec.cuda,               # type: ignore[attr-defined]
                                       empty_cache=lambda: None)
    torch.set_num_threads = rec.threads.append                                     # type: ignore[attr-defined]
    tf = types.ModuleType("transformers")

    class BitsAndBytesConfig:
        def __init__(self, **kw: Any) -> None:
            rec.bnb = kw

    class AutoTokenizer:
        @staticmethod
        def from_pretrained(path: str, **kw: Any) -> FakeTok:
            rec.tok = (path, kw)
            tok = FakeTok()
            tok.chat_template = rec.chat_template                                   # type: ignore[misc]
            return tok

    class AutoModelForCausalLM:
        @staticmethod
        def from_pretrained(path: str, **kw: Any) -> Any:
            rec.model = (path, kw)
            return types.SimpleNamespace(eval=lambda: None, device="cpu")

    tf.BitsAndBytesConfig = BitsAndBytesConfig                                      # type: ignore[attr-defined]
    tf.AutoTokenizer = AutoTokenizer                                                # type: ignore[attr-defined]
    tf.AutoModelForCausalLM = AutoModelForCausalLM                                  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "torch", torch)
    monkeypatch.setitem(sys.modules, "transformers", tf)
    rec.path = tmp_path / "Qwen2.5-7B-Instruct"
    rec.path.mkdir()
    (rec.path / "config.json").write_text("{}", encoding="utf-8")
    return rec


def test_load_on_gpu_uses_nf4_double_quant_fp16(fake_hf: types.SimpleNamespace) -> None:
    """Kế hoạch: BitsAndBytesConfig(load_in_4bit, quant_type "nf4" đặt rõ, compute fp16, double quant)."""
    tr = make(model=str(fake_hf.path), cpu_threads=2)
    tr.load()
    tr.load()                                             # nạp lần hai không nạp lại
    assert fake_hf.bnb == {"load_in_4bit": True, "bnb_4bit_quant_type": "nf4",
                           "bnb_4bit_compute_dtype": "float16", "bnb_4bit_use_double_quant": True}
    path, kw = fake_hf.model
    assert path == str(fake_hf.path) and kw["quantization_config"] is not None
    assert kw["device_map"] == {"": "cuda"} and kw["dtype"] == "float16" and kw["local_files_only"] is True
    assert fake_hf.tok == (str(fake_hf.path), {"local_files_only": True})
    assert fake_hf.threads == [] and tr._device == "cuda"          # cpu_threads chỉ có tác dụng trên CPU


def test_load_int8_none_and_bf16(fake_hf: types.SimpleNamespace) -> None:
    make(model=str(fake_hf.path), quant="int8").load()
    assert fake_hf.bnb == {"load_in_8bit": True}
    fake_hf.bnb = None
    make(model=str(fake_hf.path), quant="none").load()
    assert fake_hf.bnb is None and "quantization_config" not in fake_hf.model[1]
    make(model=str(fake_hf.path), dtype="bfloat16").load()
    assert fake_hf.bnb["bnb_4bit_compute_dtype"] == "bfloat16" and fake_hf.model[1]["dtype"] == "bfloat16"


def test_load_on_cpu_skips_quant_and_limits_threads(fake_hf: types.SimpleNamespace,
                                                    caplog: pytest.LogCaptureFixture) -> None:
    """Không có CUDA: device auto chọn CPU, nạp float32 không nén (docs/adr/0720), giới hạn luồng (0724)."""
    fake_hf.cuda = False
    tr = make(model=str(fake_hf.path), cpu_threads=3)
    with caplog.at_level("WARNING"):
        tr.load()
    kw = fake_hf.model[1]
    assert fake_hf.bnb is None and "quantization_config" not in kw
    assert kw["device_map"] == {"": "cpu"} and kw["dtype"] == "float32" and fake_hf.threads == [3]
    assert "bỏ nén nf4" in caplog.text and tr._device == "cpu"


def test_load_cuda_without_gpu_is_model_load_failed(fake_hf: types.SimpleNamespace) -> None:
    fake_hf.cuda = False
    with pytest.raises(AdapterError) as ei:
        make(model=str(fake_hf.path), device="cuda").load()
    assert ei.value.code == "MODEL_LOAD_FAILED" and fake_hf.model is None


def test_load_without_chat_template_is_model_load_failed(fake_hf: types.SimpleNamespace) -> None:
    """Bản base (không Instruct) không có chat template: báo trước khi nạp trọng số."""
    fake_hf.chat_template = None
    tr = make(model=str(fake_hf.path))
    with pytest.raises(AdapterError) as ei:
        tr.load()
    assert ei.value.code == "MODEL_LOAD_FAILED" and "chat template" in str(ei.value)
    assert fake_hf.model is None and tr._model is None


# ---- model thật (venv llm, CPU) ----

_REAL = r"""
import json, sys, time
from dubcore.core import registry
from dubcore.core.interfaces import TranslateItem
from dubcore.translate.api import TranslateContext
p = json.loads(sys.argv[1])
tr = registry.create("translate", "qwen25_hf", p)
t0 = time.monotonic(); tr.load(); load_s = time.monotonic() - t0
tr.load()
items = [TranslateItem(id=1, text="Thank you very much.", max_chars=30, speaker="SPK_0", addressee="SPK_1",
                       address_term="anh", self_term="em"),
         TranslateItem(id=2, text="Good night.", max_chars=30, speaker="SPK_1", addressee="SPK_0",
                       address_term="em", self_term="anh")]
out = tr.translate(items, "en", [], context=TranslateContext(names={"SPK_0": "Lan", "SPK_1": "Minh"}))
again = tr.translate(items, "en", [], context=TranslateContext(names={"SPK_0": "Lan", "SPK_1": "Minh"}))
dev = str(tr._model.device)
tr.unload()
print(json.dumps({"out": out, "again": again, "load_s": load_s, "device": dev}, ensure_ascii=False))
"""


@pytest.mark.model
@pytest.mark.timeout(960)          # máy dev bận: nạp model CPU có thể quá 300 s mặc định
def test_real_model_translates_on_cpu(require_venv: Callable[[str], Path],
                                      require_model: Callable[[str], Path]) -> None:
    python = require_venv("llm")
    model = require_model("Qwen2.5-0.5B-Instruct")
    env = {**os.environ, "CUDA_VISIBLE_DEVICES": "", "HF_HUB_OFFLINE": "1", "OMP_NUM_THREADS": "4"}
    params = {"model": str(model), "max_new_tokens": 256, "cpu_threads": 4}
    proc = subprocess.run([str(python), "-c", _REAL, json.dumps(params)], capture_output=True, text=True,
                          env=env, timeout=900, check=False)
    assert proc.returncode == 0, proc.stderr[-3000:]
    res = json.loads(proc.stdout.strip().splitlines()[-1])
    assert res["device"] == "cpu"
    assert len(res["out"]) == 2 and all(v.strip() for v in res["out"])
    assert res["out"] == res["again"], "cùng seed phải ra cùng bản dịch"
