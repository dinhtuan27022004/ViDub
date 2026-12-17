"""Tự kiểm bộ khung kiểm thử chung (contract_support): chọn khối YAML, chọn tầng và lý do bỏ qua cho adapter
thật thêm sau (venv khác, thiếu model, cần CUDA, chọn bằng --adapter), để adapter mới chạy được bộ kiểm thử
mà không phải sửa test. Dùng adapter giả trong gói tạm, không đụng module adapter thật."""

from __future__ import annotations

import sys
import textwrap
from pathlib import Path
from typing import Any, Iterator

import contract_support as cs
import pytest

from dubcore.core import registry
from dubcore.core.interfaces import Stage

FAKE_MODULE = "contract_fake_pkg.fake_tts"
FAKE_SOURCE = '''
from dubcore.core.interfaces import AdapterBase, Stage, TTSCapabilities
from dubcore.core.registry import register


@register(Stage.TTS, "f5tts_vi", venv="f5tts")
class FakeRealTTS(AdapterBase):
    def __init__(self, ckpt_file: str = "", vocab_file: str = "", device: str = "cuda", **_: object) -> None:
        self.capabilities = TTSCapabilities(languages=frozenset({"vi"}), sample_rate=24000, license="test",
                                            vram_gb=4.0, needs_gpu=True, clone=True)

    def load(self) -> None:
        pass

    def synthesize(self, req):
        raise NotImplementedError
'''


@pytest.fixture
def fake_real_adapter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                      registry_sandbox: Any) -> Iterator[str]:
    """MANIFEST có tts.f5tts_vi trỏ vào một module giả đăng ký adapter ở venv f5tts."""
    pkg = tmp_path / "contract_fake_pkg"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "fake_tts.py").write_text(textwrap.dedent(FAKE_SOURCE), encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setattr(registry, "MANIFEST", {"tts.f5tts_vi": FAKE_MODULE})
    try:
        yield "tts.f5tts_vi"
    finally:
        sys.modules.pop(FAKE_MODULE, None)
        sys.modules.pop("contract_fake_pkg", None)


def _env(tmp_path: Path, profile: str | None = None) -> cs.ContractEnv:
    return cs.make_contract_env(tmp_path / "data", "en", profile)


def test_split_keys_and_new_id() -> None:
    assert cs.split_keys(["tts.mock, asr.mock", "tts.mock", "", "mix.ffmpeg_mix"]) == [
        "tts.mock", "asr.mock", "mix.ffmpeg_mix"]
    import re

    assert re.fullmatch(r"job_[0-9a-hjkmnp-tv-z]{8}", cs.new_id("job"))


def test_resolutions_cover_sub_stage_disabled_mode_and_oom_fallback(tmp_path: Path) -> None:
    env = _env(tmp_path)
    keys = {key for key, _ in cs.all_resolutions(env.cfg)}
    for key in ("align.whisperx_align", "align.mock", "diarize.single_speaker", "translate.qwen25_gguf",
                "translate.nllb200", "tts.f5tts_vi", "tts.mms_tts_vie", "tts.mock", "mix.ffmpeg_mix"):
        assert key in keys, key
    gguf = [r for k, r in cs.all_resolutions(env.cfg) if k == "translate.qwen25_gguf"]
    assert gguf and all(r.oom_level == 1 for r in gguf)
    align = [r for k, r in cs.all_resolutions(env.cfg) if k == "align.whisperx_align"]
    assert align and all(r.stage_block["adapter"] == "faster_whisper" for r in align)


def test_profile_preference(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = _env(tmp_path)
    monkeypatch.setattr(cs, "cuda_available", lambda: False)
    res = [r for k, r in cs.all_resolutions(env.cfg) if k == "tts.mms_tts_vie"]
    assert cs.best_resolution(env, res, "llm").profile == "cpu_debug"     # không có CUDA: model nhỏ chạy CPU
    monkeypatch.setattr(cs, "cuda_available", lambda: True)
    assert cs.best_resolution(env, res, "llm").profile == "gpu12"
    mock = [r for k, r in cs.all_resolutions(env.cfg) if k == "tts.mock"]
    assert cs.best_resolution(env, mock, "core").profile == "dev"
    pinned = _env(tmp_path / "pin", "gpu24")
    assert cs.best_resolution(pinned, res, "llm").profile == "gpu24"


def test_model_paths_and_missing_models(tmp_path: Path) -> None:
    env = _env(tmp_path)
    block = cs.best_resolution(env, [r for k, r in cs.all_resolutions(env.cfg) if k == "asr.faster_whisper"],
                               "speech")
    assert block is not None
    paths = cs.model_paths(block.stage_block, env.models_dir)
    assert any(p.endswith("faster-whisper-large-v3") for p in paths)
    assert any("whisperx_align" in p for p in paths)                      # gồm khối con asr.align
    ghost = str(tmp_path / "x")
    assert cs.missing_models({"params": {"model": ghost}}, str(tmp_path)) == [ghost]


def test_real_adapter_of_other_venv_is_static_only_by_default(tmp_path: Path, fake_real_adapter: str,
                                                               monkeypatch: pytest.MonkeyPatch) -> None:
    """Adapter thật thuộc venv khác: tầng tĩnh chạy trong venv core; tầng chạy trong tiến trình báo cách chạy
    trong venv của nó; tầng tiến trình con chỉ chạy khi chọn bằng --adapter."""
    env = _env(tmp_path)
    [case] = cs.discover(env, [fake_real_adapter])
    assert case.spec is not None and case.venv == "f5tts" and not case.light and case.import_error is None
    assert case.res is not None and case.res.preset == "f5tts_vi"
    monkeypatch.setattr(cs, "current_envs", lambda cfg: {"core"})
    env.cfg["envs"]["f5tts"]["python"] = str(tmp_path / "khong_co" / "bin" / "python")
    assert "chưa dựng venv f5tts" in str(cs.cli_skip_reason(env, case, explicit=True))
    python = tmp_path / "f5tts" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.write_text("", encoding="utf-8")
    env.cfg["envs"]["f5tts"]["python"] = str(python)
    reason = cs.runtime_skip_reason(env, case, explicit=False)
    assert reason is not None and "--adapter tts.f5tts_vi" in reason and "f5tts" in reason
    reason = cs.cli_skip_reason(env, case, explicit=False)
    assert reason is not None and "--adapter tts.f5tts_vi" in reason


def test_real_adapter_selected_explicitly(tmp_path: Path, fake_real_adapter: str,
                                          monkeypatch: pytest.MonkeyPatch) -> None:
    """Chọn bằng --adapter: thiếu model hay thiếu CUDA thì bỏ qua với lý do rõ; đủ thì chạy."""
    env = _env(tmp_path)
    [case] = cs.discover(env, [fake_real_adapter])
    assert case.res is not None
    monkeypatch.setattr(cs, "current_envs", lambda cfg: {"f5tts"})
    python = tmp_path / "f5tts" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.write_text("", encoding="utf-8")
    env.cfg["envs"]["f5tts"]["python"] = str(python)
    monkeypatch.setattr(cs, "missing_models", lambda block, models_dir: ["/data/models/F5-TTS/model_last.pt"])
    assert "thiếu model" in str(cs.runtime_skip_reason(env, case, explicit=True))
    assert "thiếu model" in str(cs.cli_skip_reason(env, case, explicit=True))
    monkeypatch.setattr(cs, "missing_models", lambda block, models_dir: [])
    monkeypatch.setattr(cs, "cuda_available", lambda: False)
    monkeypatch.setattr(cs, "venv_cuda_available", lambda python: False)
    assert "CUDA" in str(cs.runtime_skip_reason(env, case, explicit=True))
    assert "CUDA" in str(cs.cli_skip_reason(env, case, explicit=True))
    monkeypatch.setattr(cs, "cuda_available", lambda: True)
    monkeypatch.setattr(cs, "venv_cuda_available", lambda python: True)
    assert cs.runtime_skip_reason(env, case, explicit=True) is None
    assert cs.cli_skip_reason(env, case, explicit=True) is None
    assert cs.cli_python(env, case) == str(python)
    assert cs.needs_cuda(env, case)


def test_missing_module_and_unknown_key(tmp_path: Path, registry_sandbox: Any,
                                        monkeypatch: pytest.MonkeyPatch) -> None:
    env = _env(tmp_path)
    monkeypatch.setattr(registry, "MANIFEST", {"tts.chua_co": "dubcore.adapters.tts.khong_co_module_nay"})
    [case] = cs.discover(env)
    assert case.module_missing and case.spec is None
    assert "chưa có module" in str(cs.runtime_skip_reason(env, case, explicit=True))
    with pytest.raises(KeyError):
        cs.discover(env, ["tts.khong_co"])


def test_light_adapters_run_everywhere(tmp_path: Path) -> None:
    env = _env(tmp_path)
    cases = {c.key: c for c in cs.discover(env, sorted(cs.LIGHT_KEYS))}
    for key, case in cases.items():
        assert case.light, key
        assert case.res is not None and case.res.profile == "dev", (key, case.res)
        assert cs.runtime_skip_reason(env, case, explicit=False) is None
        assert cs.cli_skip_reason(env, case, explicit=False) is None
    single = cases["diarize.single_speaker"].res
    assert single is not None and single.job_options == {"diarize": {"enabled": False}}
    assert cases["align.mock"].cli_stage is Stage.ASR
