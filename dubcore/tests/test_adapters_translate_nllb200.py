"""Adapter translate.nllb200 (NLLB-200 distilled 600M qua transformers).

Phần không cần model chạy ở venv core: tham số, capabilities theo kế hoạch (không ngữ cảnh, không
vi_max_chars, không xưng hô, không AddressSuggester, không có generate), dịch theo lô (thay _generate bằng hàm
giả), thuật ngữ glossary. Phần model thật (@pytest.mark.model) chạy trong venv llm trên CPU.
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
from dubcore.core.interfaces import AdapterError, AddressSuggester, TranslateItem, Translator
from dubcore.translate.core import call_translate

MODEL = "/data/models/nllb-200-distilled-600M"


def make(**kw: Any) -> Any:
    return registry.create("translate", "nllb200", {"model": MODEL, **kw})


def test_capabilities_follow_plan() -> None:
    assert registry.get_spec("translate", "nllb200").venv == "llm"
    tr = make()
    assert isinstance(tr, Translator) and not isinstance(tr, AddressSuggester)
    assert not hasattr(tr, "generate"), "adapter không có generate thì tác vụ lẻ dùng adapter qwen mặc định"
    caps = tr.capabilities
    assert caps.languages == frozenset({"en", "zh"}) and caps.target_languages == frozenset({"vi"})
    assert not caps.uses_context and not caps.respects_max_chars and not caps.uses_address
    assert not caps.needs_gpu and caps.vram_gb == 2.0 and "CC-BY-NC-4.0" in caps.license
    assert make(device="cpu").capabilities.vram_gb == 0.0


@pytest.mark.parametrize("bad", [{"src_codes": {"english": "eng_Latn"}}, {"tgt_code": "vi"}, {"num_beams": 0},
                                 {"batch_size": 0}, {"device": "gpu"}, {"dtype": "int8"}, {"cpu_threads": 0},
                                 {"khong_co": 1}])
def test_bad_params_are_invalid_adapter_params(bad: dict[str, Any]) -> None:
    with pytest.raises(AdapterError) as ei:
        make(**bad)
    assert ei.value.code == "INVALID_ADAPTER_PARAMS"


def test_yaml_blocks(pipeline_cfg: dict[str, Any]) -> None:
    st = registry.resolve_stage(pipeline_cfg, "translate", "cpu_debug", 0)
    tr = registry.create_from_config("translate", st)
    assert st["adapter"] == "nllb200" and tr.device == "cpu" and tr.src_codes == {"en": "eng_Latn",
                                                                                  "zh": "zho_Hans"}
    st = registry.resolve_stage(pipeline_cfg, "translate", "gpu12", 0, "nllb200")
    tr = registry.create_from_config("translate", st)
    assert (tr.num_beams, tr.max_length, tr.batch_size, tr.device) == (4, 256, 16, "auto")


def test_load_missing_model_is_model_load_failed(tmp_path: Path) -> None:
    with pytest.raises(AdapterError) as ei:
        make(model=str(tmp_path / "khong_co")).load()
    assert ei.value.code == "MODEL_LOAD_FAILED"


def test_apply_glossary_longest_first() -> None:
    from dubcore.adapters.translate.nllb200 import apply_glossary, has_terms

    text, terms = apply_glossary("老张三和老张说话", [("老张", "Lão Trương"), ("老张三", "Trương Tam")])
    assert text == "Trương Tam和Lão Trương说话" and terms == ["Trương Tam", "Lão Trương"]
    assert apply_glossary("Hello", [("老张", "Lão Trương"), ("", "x")]) == ("Hello", [])
    assert has_terms("gặp lão trương", ["Lão Trương"]) and not has_terms("gặp ông", ["Lão Trương"])


class FakeGen:
    """Thay NLLB200._generate: ghi các lô, dịch bằng bảng tra (mặc định "vi:" + câu vào)."""

    def __init__(self, table: dict[str, str] | None = None) -> None:
        self.table = table or {}
        self.batches: list[tuple[list[str], dict[str, Any]]] = []

    def __call__(self, texts: list[str], src_lang: str, **overrides: Any) -> list[str]:
        self.batches.append((list(texts), overrides))
        return [self.table.get(t, f"vi:{t}") for t in texts]


def _loaded(gen: FakeGen, **kw: Any) -> Any:
    tr = make(**kw)
    tr._model = object()
    tr._generate = gen
    return tr


def test_translate_batches_keep_order_and_report_progress() -> None:
    gen = FakeGen()
    tr = _loaded(gen, batch_size=2)
    texts = ["ccc", "a", "bb", "dddd", "", "e"]
    items = [TranslateItem(id=i + 1, text=t, max_chars=5, speaker="SPK_0", addressee="SPK_1",
                           address_term="anh") for i, t in enumerate(texts)]
    seen: list[tuple[float, str]] = []
    out = tr.translate(items, "en", [], lambda f, m: seen.append((f, m)))
    assert out == ["vi:ccc", "vi:a", "vi:bb", "vi:dddd", "", "vi:e"]
    assert [b for b, _ in gen.batches] == [["a", "e"], ["bb", "ccc"], ["dddd"]]   # lô theo độ dài
    assert seen[-1] == (1.0, "Đã dịch 6/6 câu") and len(seen) == 3


def test_call_translate_without_context() -> None:
    """Khâu gọi translate không có context= vì uses_context=False."""
    tr = _loaded(FakeGen())
    assert call_translate(tr, [TranslateItem(id=1, text="Hi.", max_chars=9)], "zh", [], None) == ["vi:Hi."]


def test_unsupported_language_and_not_loaded() -> None:
    tr = _loaded(FakeGen())
    with pytest.raises(AdapterError) as ei:
        tr.translate([TranslateItem(id=1, text="Bonjour", max_chars=9)], "fr", [])
    assert ei.value.code == "LANGUAGE_NOT_SUPPORTED"
    with pytest.raises(AdapterError) as ei:
        make().translate([TranslateItem(id=1, text="Hi", max_chars=9)], "en", [])
    assert ei.value.code == "MODEL_NOT_LOADED"


def test_glossary_substituted_and_repaired() -> None:
    src = "老张，你好。"
    gen = FakeGen({"Lão Trương，你好。": "Xin chào ông.",                 # lần đầu làm rơi thuật ngữ
                   "老张，你好。": "Xin chào Lão Trương."})                  # dịch câu gốc thì có
    tr = _loaded(gen)
    out = tr.translate([TranslateItem(id=1, text=src, max_chars=30)], "zh", [("老张", "Lão Trương")])
    assert out == ["Xin chào Lão Trương."]
    assert gen.batches[0][0] == ["Lão Trương，你好。"]
    assert gen.batches[1][1] == {"num_beams": 6, "no_repeat_ngram_size": 3}


def test_han_left_in_output_is_retried() -> None:
    calls = iter(["你好", "Xin chào"])                       # lần đầu còn chữ Hán, dịch lại thì hết
    tr = _loaded(FakeGen())
    tr._generate = lambda texts, src, **kw: [next(calls) for _ in texts]
    assert tr.translate([TranslateItem(id=1, text="你好", max_chars=10)], "zh", []) == ["Xin chào"]


# ---- load() và _generate với torch và transformers giả ----

CODES = {"eng_Latn": 256047, "zho_Hans": 256200, "vie_Latn": 256185}


class FakeNllbTok:
    unk_token_id = 3

    def __init__(self, codes: dict[str, int]) -> None:
        self.codes = codes
        self.src_lang = "eng_Latn"
        self.calls: list[tuple[str, list[str], dict[str, Any]]] = []

    def convert_tokens_to_ids(self, token: str) -> int:
        return self.codes.get(token, self.unk_token_id)

    def __call__(self, texts: list[str], **kw: Any) -> Any:
        self.calls.append((self.src_lang, list(texts), kw))
        enc = types.SimpleNamespace(to=lambda _device: {"input_ids": [[1]] * len(texts)})
        return enc

    def batch_decode(self, ids: list[Any], skip_special_tokens: bool) -> list[str]:
        assert skip_special_tokens
        return [f" câu {k}  " for k in range(len(ids))]


@pytest.fixture
def fake_nllb(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> types.SimpleNamespace:
    rec = types.SimpleNamespace(cuda=False, codes=dict(CODES), threads=[], tok=None, model_kw=None, gen=[],
                                device=None)
    torch = types.ModuleType("torch")
    torch.float16, torch.bfloat16, torch.float32 = "float16", "bfloat16", "float32"   # type: ignore[attr-defined]
    torch.cuda = types.SimpleNamespace(is_available=lambda: rec.cuda,               # type: ignore[attr-defined]
                                       empty_cache=lambda: None)
    torch.set_num_threads = rec.threads.append                                     # type: ignore[attr-defined]
    torch.inference_mode = contextlib.nullcontext                                  # type: ignore[attr-defined]
    tf = types.ModuleType("transformers")

    class FakeSeq2Seq:
        device = "cpu"

        def to(self, device: str) -> FakeSeq2Seq:
            rec.device = device
            return self

        def eval(self) -> None:
            return None

        def generate(self, **kw: Any) -> list[list[int]]:
            rec.gen.append(kw)
            return [[0]] * len(kw["input_ids"])

    class AutoTokenizer:
        @staticmethod
        def from_pretrained(path: str, **kw: Any) -> FakeNllbTok:
            rec.tok = FakeNllbTok(rec.codes)
            return rec.tok

    class AutoModelForSeq2SeqLM:
        @staticmethod
        def from_pretrained(path: str, **kw: Any) -> FakeSeq2Seq:
            rec.model_kw = (path, kw)
            return FakeSeq2Seq()

    tf.AutoTokenizer = AutoTokenizer                                                # type: ignore[attr-defined]
    tf.AutoModelForSeq2SeqLM = AutoModelForSeq2SeqLM                                # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "torch", torch)
    monkeypatch.setitem(sys.modules, "transformers", tf)
    rec.path = tmp_path / "nllb-200-distilled-600M"
    rec.path.mkdir()
    (rec.path / "config.json").write_text("{}", encoding="utf-8")
    return rec


def test_load_checks_language_codes(fake_nllb: types.SimpleNamespace) -> None:
    del fake_nllb.codes["zho_Hans"]
    with pytest.raises(AdapterError) as ei:
        make(model=str(fake_nllb.path)).load()
    assert ei.value.code == "MODEL_LOAD_FAILED" and ei.value.details["codes"] == ["zho_Hans"]
    assert fake_nllb.model_kw is None


def test_generate_sets_source_code_forced_bos_beams(fake_nllb: types.SimpleNamespace) -> None:
    """Mỗi lô đặt tokenizer.src_lang theo ngôn ngữ nguồn; forced_bos_token_id là mã vie_Latn; num_beams,
    max_length của YAML; câu vào cắt ở 512 token (model card)."""
    tr = make(model=str(fake_nllb.path), cpu_threads=2, batch_size=2)
    tr.load()
    assert fake_nllb.device == "cpu" and fake_nllb.model_kw[1]["dtype"] == "float32"
    assert fake_nllb.model_kw[1]["local_files_only"] is True and fake_nllb.threads == [2]
    out = tr.translate([TranslateItem(id=k, text=f"句子{k}。", max_chars=20) for k in range(3)], "zh", [])
    assert out == ["câu 0", "câu 1", "câu 0"]                # 2 lô (2 + 1 câu), cắt khoảng trắng
    assert [c[0] for c in fake_nllb.tok.calls] == ["zho_Hans", "zho_Hans"]
    assert fake_nllb.tok.calls[0][2] == {"return_tensors": "pt", "padding": True, "truncation": True,
                                         "max_length": 512}
    gen = fake_nllb.gen[0]
    assert gen["forced_bos_token_id"] == CODES["vie_Latn"] and gen["num_beams"] == 4
    assert gen["max_length"] == 256 and gen["do_sample"] is False
    tr.translate([TranslateItem(id=9, text="Hello.", max_chars=20)], "en", [])
    assert fake_nllb.tok.calls[-1][0] == "eng_Latn"
    tr.unload()
    assert tr._model is None and tr._tgt_id is None


def test_load_on_gpu_uses_fp16(fake_nllb: types.SimpleNamespace) -> None:
    fake_nllb.cuda = True
    make(model=str(fake_nllb.path), cpu_threads=2).load()
    assert fake_nllb.device == "cuda" and fake_nllb.model_kw[1]["dtype"] == "float16"
    assert fake_nllb.threads == []
    fake_nllb.cuda = False
    with pytest.raises(AdapterError) as ei:
        make(model=str(fake_nllb.path), device="cuda").load()
    assert ei.value.code == "MODEL_LOAD_FAILED"


# ---- model thật (venv llm, CPU) ----

_REAL = r"""
import json, sys
from dubcore.core import registry
from dubcore.core.interfaces import TranslateItem
tr = registry.create("translate", "nllb200", json.loads(sys.argv[1]))
tr.load()
out = tr.translate([TranslateItem(id=1, text="I never said she stole my money.", max_chars=40)], "en", [])
zh = tr.translate([TranslateItem(id=2, text="老张，我们明天见。", max_chars=40)], "zh",
                  [("老张", "Lão Trương")])
tr.unload()
print(json.dumps({"en": out, "zh": zh}, ensure_ascii=False))
"""


@pytest.mark.model
@pytest.mark.timeout(960)          # máy dev bận: nạp model CPU có thể quá 300 s mặc định
def test_real_nllb_on_cpu(require_venv: Callable[[str], Path], require_model: Callable[[str], Path]) -> None:
    python = require_venv("llm")
    model = require_model("nllb-200-distilled-600M")
    env = {**os.environ, "CUDA_VISIBLE_DEVICES": "", "HF_HUB_OFFLINE": "1", "OMP_NUM_THREADS": "4"}
    params = {"model": str(model), "device": "cpu", "cpu_threads": 4}
    proc = subprocess.run([str(python), "-c", _REAL, json.dumps(params)],
                          capture_output=True, text=True, env=env, timeout=900, check=False)
    assert proc.returncode == 0, proc.stderr[-3000:]
    res = json.loads(proc.stdout.strip().splitlines()[-1])
    assert "tiền" in res["en"][0].lower()
    assert "Lão Trương" in res["zh"][0]
