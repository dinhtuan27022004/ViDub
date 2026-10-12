"""Adapter tts.mms_tts_vie (facebook/mms-tts-vie, VITS).

Phần không cần model chạy ở venv core với tokenizer, model VITS và torch giả: capabilities theo kế hoạch
(không clone, chỉ NONE và SPEED), chuẩn bị văn bản, tách cụm ở dấu câu, nối khoảng lặng, mã lỗi. Phần model
thật (@pytest.mark.model) chạy trong venv llm trên CPU: speaking_rate rút đúng tỉ lệ, seed tất định, 16 kHz.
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

import numpy as np
import pytest
import soundfile as sf

from dubcore.core import registry
from dubcore.core.interfaces import AdapterError, TTSAdapter, TTSRequest, VoiceRef, stage_error
from dubcore.core.interfaces import DurationControl as DC
from dubcore.tts.duration import duration_factor_range, supported_duration_modes

MODEL = "/data/models/mms-tts-vie"
SR = 16_000
VOCAB = set(" '-_abcdeghiklmnopqrstuvxyàáâãèéêìíòóôõùúýăđĩũơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ–")


def make(**kw: Any) -> Any:
    return registry.create("tts", "mms_tts_vie", {"model": MODEL, **kw})


def test_capabilities_follow_plan() -> None:
    assert registry.get_spec("tts", "mms_tts_vie").venv == "llm"
    tts = make()
    assert isinstance(tts, TTSAdapter)
    caps = tts.capabilities
    assert caps.languages == frozenset({"vi"}) and caps.sample_rate == SR
    assert not caps.clone and not caps.clone_per_line and not caps.needs_ref_text
    assert caps.duration_controls == frozenset({DC.NONE, DC.SPEED}) and caps.speed_range == (0.7, 1.5)
    assert not caps.needs_gpu and caps.vram_gb == 0.5 and caps.seed_deterministic
    assert make(device="cpu").capabilities.vram_gb == 0.0
    assert supported_duration_modes(caps)[:2] == [1, 2]
    assert duration_factor_range(caps) == (0.77, 1.43)
    assert "CC-BY-NC-4.0" in caps.license


@pytest.mark.parametrize("bad", [{"device": "gpu"}, {"pause_s": 2.0}, {"top_db": 0}, {"model": ""},
                                 {"cpu_threads": 0}, {"khong_co": 1}])
def test_bad_params_are_invalid_adapter_params(bad: dict[str, Any]) -> None:
    with pytest.raises(AdapterError) as ei:
        make(**bad)
    assert ei.value.code == "INVALID_ADAPTER_PARAMS"


def test_yaml_blocks(pipeline_cfg: dict[str, Any]) -> None:
    st = registry.resolve_stage(pipeline_cfg, "tts", "cpu_debug", 0)
    tts = registry.create_from_config("tts", st)
    assert st["adapter"] == "mms_tts_vie" and tts.device == "cpu" and tts.cpu_threads == 4
    st = registry.resolve_stage(pipeline_cfg, "tts", "gpu12", 0, "mms_tts_vie")
    tts = registry.create_from_config("tts", st)
    assert tts.device == "auto" and tts.cpu_threads is None     # GPU khi có, không thì CPU (docs/adr/0723)


def test_load_missing_model_is_model_load_failed(tmp_path: Path) -> None:
    with pytest.raises(AdapterError) as ei:
        make(model=str(tmp_path / "khong_co")).load()
    assert ei.value.code == "MODEL_LOAD_FAILED"


# ---- văn bản ----

def _with_vocab(**kw: Any) -> Any:
    tts = make(**kw)
    tts._vocab = frozenset(VOCAB)
    return tts


def test_phrases_normalize_lowercase_map_foreign_letters_and_split() -> None:
    tts = _with_vocab()
    assert tts.phrases("Ừ.") == ["ừ"]
    assert tts.phrases("Fred, John và Zoe gặp nhau lúc 10:30!") == \
        ["phred", "giohn và doe gặp nhau lúc mười giờ ba mươi phút"]
    assert tts.phrases("Wow… thật sao?") == ["uou", "thật sao"]
    assert tts.phrases("...!?") == [] and tts.phrases("@@") == []


# ---- synthesize với model và torch giả ----

class FakeOut:
    def __init__(self, wav: np.ndarray) -> None:
        self.waveform = [FakeArr(wav)]


class FakeArr:
    def __init__(self, wav: np.ndarray) -> None:
        self.wav = wav

    def float(self) -> FakeArr:
        return self

    def cpu(self) -> FakeArr:
        return self

    def numpy(self) -> np.ndarray:
        return self.wav


class FakeEnc(dict):  # type: ignore[type-arg]
    def to(self, _device: Any) -> FakeEnc:
        return self


class FakeTok:
    def __call__(self, text: str, return_tensors: str) -> FakeEnc:
        return FakeEnc(text=text)


class FakeVits:
    """Mỗi cụm: 0,2 s lặng + tiếng sin dài 0,1 s mỗi chữ / speaking_rate + 0,2 s lặng."""

    device = "cpu"

    def __init__(self) -> None:
        self.speaking_rate = 1.0
        self.calls: list[tuple[str, float]] = []

    def __call__(self, text: str) -> FakeOut:
        self.calls.append((text, self.speaking_rate))
        n = int(SR * 0.1 * len(text.replace(" ", "")) / self.speaking_rate)
        tone = 0.5 * np.sin(2 * np.pi * 220 * np.arange(n) / SR)
        pad = np.zeros(int(0.2 * SR))
        return FakeOut(np.concatenate([pad, tone, pad]).astype(np.float32))


@pytest.fixture
def fake_torch(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    seeds: list[int] = []
    mod = types.ModuleType("torch")
    mod.manual_seed = seeds.append                       # type: ignore[attr-defined]
    mod.inference_mode = contextlib.nullcontext          # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "torch", mod)
    return seeds


def _loaded(**kw: Any) -> tuple[Any, FakeVits]:
    tts = _with_vocab(**kw)
    model = FakeVits()
    tts._tok, tts._model = FakeTok(), model
    return tts, model


def test_synthesize_joins_phrases_with_pause(fake_torch: list[int], tmp_path: Path) -> None:
    tts, model = _loaded(pause_s=0.15)
    ref = VoiceRef(wav_path=tmp_path / "ref.wav", text="hello", lang="en")
    res = tts.synthesize(TTSRequest(text="Ừ, được.", out_path=tmp_path / "a.wav", ref=ref, seed=7))
    info = sf.info(str(res.wav_path))
    assert (info.samplerate, info.channels, info.subtype) == (SR, 1, "PCM_16")
    # hai cụm "ừ" (0,1 s) và "được" (0,4 s), mỗi cụm giữ 0,04 s lặng hai đầu, nối 0,15 s lặng; khung đo 25 ms
    # của speech_bounds tính thêm khoảng 35 ms mỗi cụm
    assert res.duration == pytest.approx(0.1 + 0.4 + 4 * 0.04 + 0.15 + 2 * 0.035, abs=0.02)
    assert [c[0] for c in model.calls] == ["ừ", "được"] and fake_torch == [7, 8]
    assert res.sample_rate == SR and res.control is DC.NONE and res.speed == 1.0
    assert res.meta["ref_ignored"] is True and res.meta["n_chunks"] == 2
    assert model.speaking_rate == 1.0


def test_speed_sets_speaking_rate_and_shortens_pause(fake_torch: list[int], tmp_path: Path) -> None:
    tts, model = _loaded()
    slow = tts.synthesize(TTSRequest(text="một, hai", out_path=tmp_path / "1.wav", seed=1))
    fast = tts.synthesize(TTSRequest(text="một, hai", out_path=tmp_path / "2.wav", seed=1, control=DC.SPEED,
                                     speed=1.25))
    assert [c[1] for c in model.calls] == [1.0, 1.0, 1.25, 1.25] and model.speaking_rate == 1.0
    assert fast.speed == 1.25 and fast.control is DC.SPEED
    assert fast.duration < slow.duration


class FakeVitsRateKwarg(FakeVits):
    """Như transformers main: forward nhận speaking_rate (None thì dùng thuộc tính)."""

    def forward(self, text: str, speaking_rate: float | None = None) -> FakeOut:
        self.kw_rates.append(speaking_rate)
        return FakeVits.__call__(self, text)

    def __init__(self) -> None:
        super().__init__()
        self.kw_rates: list[float | None] = []

    def __call__(self, text: str, speaking_rate: float | None = None) -> FakeOut:  # type: ignore[override]
        return self.forward(text, speaking_rate)


def test_speaking_rate_passed_to_forward_when_supported(fake_torch: list[int], tmp_path: Path) -> None:
    """Spec: truyền speaking_rate vào forward khi bản transformers có tham số này, vẫn đặt thuộc tính."""
    from dubcore.adapters.tts.mms_tts_vie import accepts_speaking_rate

    assert accepts_speaking_rate(FakeVitsRateKwarg()) is True
    assert accepts_speaking_rate(FakeVits()) is False          # transformers 4.57.6: chỉ có thuộc tính
    tts = _with_vocab()
    model = FakeVitsRateKwarg()
    tts._tok, tts._model, tts._rate_kwarg = FakeTok(), model, accepts_speaking_rate(model)
    tts.synthesize(TTSRequest(text="một, hai", out_path=tmp_path / "k.wav", seed=1, control=DC.SPEED,
                              speed=1.25))
    assert model.kw_rates == [1.25, 1.25] and [c[1] for c in model.calls] == [1.25, 1.25]
    assert model.speaking_rate == 1.0


@pytest.mark.parametrize("req,code", [
    ({"lang": "en"}, "LANGUAGE_NOT_SUPPORTED"),
    ({"control": DC.TOTAL_DURATION, "target_duration": 2.0}, "DURATION_CONTROL_UNSUPPORTED"),
    ({"control": DC.TOKENS, "target_duration": 2.0}, "DURATION_CONTROL_UNSUPPORTED"),
    ({"control": DC.SPEED, "speed": 1.8}, "INVALID_DURATION_FACTOR"),
    ({"text": "!!!"}, "EMPTY_AUDIO"),
])
def test_errors_have_codes(req: dict[str, Any], code: str, fake_torch: list[int], tmp_path: Path) -> None:
    tts, _ = _loaded()
    with pytest.raises(AdapterError) as ei:
        tts.synthesize(TTSRequest(**{"text": "xin chào", "out_path": tmp_path / "x.wav", **req}))
    assert ei.value.code == code
    error, exit_code = stage_error("tts", ei.value)
    assert (error["code"], exit_code) == ("TTS_FAILED", 15)


def test_not_loaded(tmp_path: Path) -> None:
    with pytest.raises(AdapterError) as ei:
        make().synthesize(TTSRequest(text="xin chào", out_path=tmp_path / "x.wav"))
    assert ei.value.code == "MODEL_NOT_LOADED"


# ---- load() với torch và transformers giả ----

@pytest.fixture
def fake_vits(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> types.SimpleNamespace:
    rec = types.SimpleNamespace(cuda=False, sr=SR, threads=[], hooks=[], device=None, rate_kwarg=False)
    torch = types.ModuleType("torch")
    torch.cuda = types.SimpleNamespace(is_available=lambda: rec.cuda,               # type: ignore[attr-defined]
                                       empty_cache=lambda: None)
    torch.set_num_threads = rec.threads.append                                     # type: ignore[attr-defined]
    tf = types.ModuleType("transformers")

    class Model:
        def __init__(self) -> None:
            self.config = types.SimpleNamespace(sampling_rate=rec.sr)
            self.duration_predictor = types.SimpleNamespace(register_forward_hook=rec.hooks.append)
            self.speaking_rate = 1.0
            if rec.rate_kwarg:
                self.forward = lambda input_ids=None, speaking_rate=None: None
            else:
                self.forward = lambda input_ids=None, attention_mask=None: None

        def to(self, device: str) -> Model:
            rec.device = device
            return self

        def eval(self) -> None:
            return None

    class VitsModel:
        @staticmethod
        def from_pretrained(path: str, **kw: Any) -> Model:
            assert kw == {"local_files_only": True}
            return Model()

    class AutoTokenizer:
        @staticmethod
        def from_pretrained(path: str, **kw: Any) -> Any:
            return types.SimpleNamespace(get_vocab=lambda: {c: i for i, c in enumerate(sorted(VOCAB))} | {
                "<unk>": 99})

    tf.VitsModel = VitsModel                                                        # type: ignore[attr-defined]
    tf.AutoTokenizer = AutoTokenizer                                                # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "torch", torch)
    monkeypatch.setitem(sys.modules, "transformers", tf)
    rec.path = tmp_path / "mms-tts-vie"
    rec.path.mkdir()
    (rec.path / "config.json").write_text("{}", encoding="utf-8")
    return rec


def test_load_sets_noise_hook_vocab_and_threads(fake_vits: types.SimpleNamespace) -> None:
    tts = make(model=str(fake_vits.path), cpu_threads=2, noise_scale=0.5, noise_scale_duration=0.6)
    tts.load()
    tts.load()                                            # nạp lần hai không nạp lại
    assert fake_vits.device == "cpu" and fake_vits.threads == [2] and len(fake_vits.hooks) == 1
    assert (tts._model.noise_scale, tts._model.noise_scale_duration) == (0.5, 0.6)
    assert tts._vocab == frozenset(VOCAB) and tts._rate_kwarg is False      # bỏ "<unk>" nhiều ký tự
    tts.unload()
    assert tts._model is None and tts._tok is None and tts._rate_kwarg is False


def test_load_detects_speaking_rate_kwarg_and_gpu(fake_vits: types.SimpleNamespace) -> None:
    fake_vits.cuda, fake_vits.rate_kwarg = True, True
    tts = make(model=str(fake_vits.path), cpu_threads=2)
    tts.load()
    assert fake_vits.device == "cuda" and fake_vits.threads == [] and tts._rate_kwarg is True


@pytest.mark.parametrize("change", [{"sr": 22_050}, {"device": "cuda"}])
def test_load_failures_are_model_load_failed(change: dict[str, Any],
                                             fake_vits: types.SimpleNamespace) -> None:
    """Model ra sample rate khác 16 kHz đã khai, hoặc đặt cuda mà không có GPU: MODEL_LOAD_FAILED."""
    fake_vits.sr = change.get("sr", SR)
    tts = make(model=str(fake_vits.path), device=change.get("device", "auto"))
    with pytest.raises(AdapterError) as ei:
        tts.load()
    assert ei.value.code == "MODEL_LOAD_FAILED" and tts._model is None


# ---- model thật (venv llm, CPU) ----

_REAL = r"""
import json, sys, time
from pathlib import Path
from dubcore.core import registry
from dubcore.core.audio_utils import speech_span
from dubcore.core.interfaces import TTSRequest, DurationControl as DC
p, out = json.loads(sys.argv[1]), Path(sys.argv[2])
tts = registry.create("tts", "mms_tts_vie", p)
tts.load()
text = "Tôi chưa từng nói cô ấy lấy tiền của tôi."
res = {}
for name, kw in {"a": {}, "b": {}, "fast": {"control": DC.SPEED, "speed": 1.25},
                 "slow": {"control": DC.SPEED, "speed": 0.8}}.items():
    r = tts.synthesize(TTSRequest(text=text, out_path=out / f"{name}.wav", seed=1234, **kw))
    res[name] = {"span": speech_span(r.wav_path), "dur": r.duration, "sr": r.sample_rate}
tts.unload()
print(json.dumps(res))
"""


@pytest.mark.model
@pytest.mark.timeout(660)          # máy dev bận: nạp model CPU có thể quá 300 s mặc định
def test_real_mms_speed_and_seed(require_venv: Callable[[str], Path], require_model: Callable[[str], Path],
                                 tmp_path: Path) -> None:
    python = require_venv("llm")
    model = require_model("mms-tts-vie")
    env = {**os.environ, "CUDA_VISIBLE_DEVICES": "", "HF_HUB_OFFLINE": "1", "OMP_NUM_THREADS": "4"}
    params = {"model": str(model), "device": "cpu", "cpu_threads": 4}
    proc = subprocess.run([str(python), "-c", _REAL, json.dumps(params), str(tmp_path)],
                          capture_output=True, text=True, env=env, timeout=600, check=False)
    assert proc.returncode == 0, proc.stderr[-3000:]
    res = json.loads(proc.stdout.strip().splitlines()[-1])
    assert res["a"]["sr"] == SR and res["a"]["dur"] == res["b"]["dur"], "cùng seed phải cùng độ dài"
    assert 1.5 < res["a"]["span"] < 5.0
    # speaking_rate chính xác nhờ hook làm tròn tích luỹ: lệch tỉ lệ không quá 3 %
    assert res["fast"]["span"] / res["a"]["span"] == pytest.approx(1 / 1.25, rel=0.03)
    assert res["slow"]["span"] / res["a"]["span"] == pytest.approx(1 / 0.8, rel=0.03)
