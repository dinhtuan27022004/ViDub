"""Nạp cấu hình: includes, mở rộng ${VAR} / ${VAR:-mặc định}, tuỳ chọn job mặc định."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from dubcore.core import config
from dubcore.core.interfaces import AdapterError


def test_expand_plain_and_default() -> None:
    env = {"A": "/x", "EMPTY": ""}
    assert config.expand_env("${A}/models", env) == "/x/models"
    assert config.expand_env("${B:-/fallback}/m", env) == "/fallback/m"
    assert config.expand_env("${EMPTY:-dflt}", env) == "dflt"  # rỗng cũng dùng mặc định như shell
    assert config.expand_env("${A:-unused}", env) == "/x"
    assert config.expand_env("no vars $HOME and $ alone", env) == "no vars $HOME and $ alone"


def test_expand_nested_default_and_builtin_defaults() -> None:
    assert config.expand_env("${M:-${DUB_DATA_DIR:-/data}/models}", {}) == "/data/models"
    assert config.expand_env("${M:-${X:-a}-${Y:-b}}", {"Y": "y"}) == "a-y"
    # DUB_DATA_DIR và DUB_VENVS_DIR có mặc định riêng khi chưa đặt, kể cả viết không kèm :-
    assert config.expand_env("${DUB_DATA_DIR}/jobs", {}) == "/data/jobs"
    assert config.expand_env("${DUB_VENVS_DIR}/core/bin/python", {}) == "/opt/venvs/core/bin/python"
    assert config.expand_env("${DUB_DATA_DIR}", {"DUB_DATA_DIR": "/srv"}) == "/srv"


def test_expand_is_recursive_on_values_only() -> None:
    data: dict[str, Any] = {"${KEY}": ["${A}", {"b": "${A:-z}"}, 3, None, True], "t": ("${A}",), "n": 1.5}
    out = config.expand_env(data, {"A": "v"})
    assert out == {"${KEY}": ["v", {"b": "v"}, 3, None, True], "t": ("v",), "n": 1.5}


@pytest.mark.parametrize("bad", ["${UNSET_VAR_X}", "${", "${1A}", "${A", "${A:-x", "${A-x}", "${}"])
def test_expand_errors_are_invalid_adapter_params(bad: str) -> None:
    with pytest.raises(AdapterError) as ei:
        config.expand_env(bad, {})
    assert ei.value.code == "INVALID_ADAPTER_PARAMS"


def test_unset_variable_error_names_the_variable() -> None:
    with pytest.raises(AdapterError) as ei:
        config.expand_env("${HF_SECRET_PATH}/x", {})
    assert ei.value.details["variable"] == "HF_SECRET_PATH"


def _write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def test_load_config_merges_includes_and_skips_missing(tmp_path: Path) -> None:
    main = _write(
        tmp_path / "pipeline.yaml",
        """
includes: [extra.yaml, missing.yaml]
stages:
  tts: {adapter: a, params: {x: 1, y: "${DATA:-/d}/m"}}
presets:
  tts:
    b: {adapter: b}
""",
    )
    _write(
        tmp_path / "extra.yaml",
        """
presets:
  tts:
    c: {adapter: c, params: {p: "${DATA}/c"}}
stages:
  tts: {params: {y: 2}}
""",
    )
    cfg = config.load_config(main, env={"DATA": "/srv"})
    assert "includes" not in cfg
    assert set(cfg["presets"]["tts"]) == {"b", "c"}
    assert cfg["presets"]["tts"]["c"]["params"]["p"] == "/srv/c"
    assert cfg["stages"]["tts"]["params"] == {"x": 1, "y": 2}
    raw = config.load_config(main, expand=False)
    assert raw["presets"]["tts"]["c"]["params"]["p"] == "${DATA}/c"


def test_load_config_errors(tmp_path: Path) -> None:
    with pytest.raises(AdapterError) as ei:
        config.load_config(tmp_path / "nope.yaml")
    assert ei.value.code == "INVALID_ADAPTER_PARAMS"
    bad = _write(tmp_path / "bad.yaml", "stages: [unclosed\n")
    with pytest.raises(AdapterError):
        config.load_config(bad)
    lst = _write(tmp_path / "list.yaml", "- a\n- b\n")
    with pytest.raises(AdapterError):
        config.load_config(lst)
    wrong = _write(tmp_path / "wrong.yaml", "stages: 3\n")
    with pytest.raises(AdapterError):
        config.load_config(wrong)
    assert config.load_config(_write(tmp_path / "empty.yaml", "# trống\n")) == {}


def test_config_fingerprint_changes_with_main_file_and_includes(tmp_path: Path) -> None:
    main = _write(tmp_path / "pipeline.yaml", "includes: [extra.yaml]\nstages: {}\n")
    before = config.config_fingerprint(main)
    assert [name for name, _, _ in before] == ["pipeline.yaml"]  # include chưa có thì bỏ qua
    assert config.config_fingerprint(main) == before
    _write(tmp_path / "extra.yaml", "stages: {}\n")
    with_include = config.config_fingerprint(main)
    assert with_include != before
    _write(main, "includes: [extra.yaml]\nstages: {asr: {}}\n")
    assert config.config_fingerprint(main) != with_include
    assert config.config_fingerprint(tmp_path / "nope" / "pipeline.yaml") == ()


def test_default_config_path_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, repo_root: Path) -> None:
    monkeypatch.delenv("DUB_CONFIG", raising=False)
    monkeypatch.delenv("DUB_ROOT", raising=False)
    assert config.default_config_path() == repo_root / "configs" / "pipeline.yaml"
    assert config.repo_root() == repo_root
    monkeypatch.setenv("DUB_ROOT", str(tmp_path))
    assert config.default_config_path() == tmp_path.resolve() / "configs" / "pipeline.yaml"
    monkeypatch.setenv("DUB_CONFIG", str(tmp_path / "x.yaml"))
    assert config.default_config_path() == tmp_path / "x.yaml"


def test_default_profile(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DUB_PROFILE", raising=False)
    assert config.default_profile() == "gpu12"
    monkeypatch.setenv("DUB_PROFILE", "dev")
    assert config.default_profile() == "dev"


def test_repo_pipeline_yaml_follows_conventions(pipeline_cfg: dict[str, Any]) -> None:
    cfg = pipeline_cfg
    assert cfg["interface_version"] == "1.0"
    assert set(cfg["profiles"]) >= {"gpu12", "gpu24", "cpu_debug", "dev"}
    assert set(cfg["envs"]) >= {"core", "demucs", "speech", "llm", "gguf", "f5tts", "indextts", "xtts"}
    for name, env in cfg["envs"].items():
        assert env["python"] == f"/opt/venvs/{name}/bin/python"
    assert cfg["models_dir"] == "/data/models"
    assert cfg["paths"] == {
        "data_dir": "/data",
        "jobs_dir": "/data/jobs",
        "voices_dir": "/data/voices",
        "models_dir": "/data/models",
    }
    assert cfg["stages"]["tts"]["adapter"] == "indextts25_vi"         # ADR 0992: Run 3 là TTS mặc định
    assert cfg["stages"]["translate"]["adapter"] == "llm_api"          # ADR 0500: LLM qua API
    assert {"xah", "openrouter", "xai", "qwen25_hf"} <= set(cfg["presets"]["translate"])
    assert set(cfg["presets"]["tts"]) >= {
        "f5tts_vi",
        "vixtts",
        "indextts25_base",
        "indextts2_vi",
        "mms_tts_vie",
    }
    assert "indextts25_vi" not in cfg["presets"]["tts"]   # trùng khối gốc thì job mặc định thành model thật
    assert "nllb200" in cfg["presets"]["translate"]
    assert cfg["bench"]["suites"]["tts"]["presets"][:2] == ["indextts25_vi", "indextts2_vi"]
    assert config.profile_device(cfg, "dev") == "cpu"
    assert config.profile_device(cfg, "gpu12") == "cuda"


def test_live_config_uses_environment(monkeypatch: pytest.MonkeyPatch, repo_root: Path) -> None:
    monkeypatch.setenv("DUB_DATA_DIR", "/mnt/dub")
    monkeypatch.setenv("DUB_VENVS_DIR", "/mnt/venvs")
    cfg = config.load_config(repo_root / "configs" / "pipeline.yaml")
    assert cfg["envs"]["f5tts"]["python"] == "/mnt/venvs/f5tts/bin/python"
    assert (
        cfg["presets"]["tts"]["f5tts_vi"]["params"]["vocoder_local_path"] == "/mnt/dub/models/vocos-mel-24khz"
    )
    assert config.default_paths(cfg)["voices_dir"] == "/mnt/dub/voices"


def test_default_job_options_and_merge(pipeline_cfg: dict[str, Any]) -> None:
    opts = config.default_job_options(pipeline_cfg)
    assert opts == {
        "source_lang": "auto",
        "diarize": {"enabled": True, "min_speakers": None, "max_speakers": None},
        "translation": {"adapter": "llm_api", "max_chars_per_second": 17, "min_fill": 0.85, "glossary": []},
        "tts": {"adapter": "indextts25_vi", "duration_mode": 2, "default_voice": "clone"},
        "mix": {"ducking_db": -12, "max_atempo": 1.3, "burn_subtitles": False},
    }
    merged = config.with_default_options(pipeline_cfg, {"tts": {"adapter": "f5tts_vi"}, "extra": 1})
    assert merged["tts"] == {"adapter": "f5tts_vi", "duration_mode": 2, "default_voice": "clone"}
    assert merged["extra"] == 1
    assert config.with_default_run(None) == {
        "run_no": 1,
        "from_stage": None,
        "only_stale": False,
        "keep_manual_edits": True,
    }
    assert config.with_default_run({"from_stage": "tts"}, run_no=3)["run_no"] == 3


def test_default_paths_without_paths_block(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DUB_DATA_DIR", raising=False)
    assert config.default_paths({}) == {
        "data_dir": "/data",
        "jobs_dir": "/data/jobs",
        "voices_dir": "/data/voices",
        "models_dir": "/data/models",
    }


def test_deep_merge_does_not_alias_inputs() -> None:
    base = {"a": {"b": [1]}}
    over = {"a": {"c": {"d": 1}}}
    out = config.deep_merge(base, over)
    out["a"]["b"].append(2)
    out["a"]["c"]["d"] = 5
    assert base == {"a": {"b": [1]}}
    assert over == {"a": {"c": {"d": 1}}}
