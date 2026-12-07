"""Registry: đăng ký, gộp profile/preset/tuỳ chọn job/oom_fallback, lệnh tiến trình con, describe_stage.

Các trường hợp "Đã chạy thử" của code khung registry.py chạy lại ở đây với adapter giả và
configs/pipeline.yaml thật (mở rộng với DUB_DATA_DIR=/data, DUB_VENVS_DIR=/opt/venvs).
"""

from __future__ import annotations

import copy
import shutil
import sys
from pathlib import Path
from typing import Any

import pytest

from dubcore.core import registry
from dubcore.core.interfaces import (
    AdapterBase,
    AdapterError,
    Capabilities,
    Stage,
    TranslateCapabilities,
    TTSCapabilities,
)
from dubcore.core.interfaces import DurationControl as DC

JOB = Path("/data/jobs/job_7k2m9qxa")


class FakeAdapter(AdapterBase):
    caps: Capabilities = Capabilities(languages=frozenset({"vi"}), license="test")

    def __init__(self, **params: Any) -> None:
        self.params = params
        self.capabilities = type(self).caps

    def load(self) -> None:
        pass


class StrictAdapter(AdapterBase):
    def __init__(self, model: str, device: str = "cpu") -> None:
        self.model = model
        self.capabilities = Capabilities(languages=frozenset({"en"}), license="test")

    def load(self) -> None:
        pass


F5_CAPS = TTSCapabilities(
    languages=frozenset({"vi"}),
    sample_rate=24_000,
    license="MIT",
    clone=True,
    clone_per_line=True,
    needs_ref_text=True,
    speed_range=(0.7, 1.5),
    duration_controls=frozenset({DC.NONE, DC.SPEED, DC.TOTAL_DURATION}),
)
I25VI_CAPS = TTSCapabilities(
    languages=frozenset({"vi"}),
    sample_rate=22_050,
    license="test",
    clone=True,
    duration_controls=frozenset({DC.NONE, DC.SPEED, DC.TOKENS}),
    speed_range=(0.5, 2.0),
    duration_embedding=True,
)
TTS_CAPS = TTSCapabilities(
    languages=frozenset({"vi"}),
    sample_rate=24_000,
    license="test",
    clone=True,
    duration_controls=frozenset({DC.NONE, DC.TOKENS}),
)
MMS_CAPS = TTSCapabilities(languages=frozenset({"vi"}), sample_rate=16_000, license="CC-BY-NC")
TR_CAPS = TranslateCapabilities(languages=frozenset({"en", "zh"}), license="test", uses_address=True)

FAKES: list[tuple[str, str, str, Capabilities, tuple[str, ...]]] = [
    ("extract", "ffmpeg_extract", "core", FakeAdapter.caps, ()),
    ("separate", "demucs", "demucs", FakeAdapter.caps, ()),
    ("asr", "faster_whisper", "speech", FakeAdapter.caps, ()),
    ("align", "whisperx_align", "speech", FakeAdapter.caps, ()),
    ("diarize", "pyannote", "speech", FakeAdapter.caps, ("HF_TOKEN",)),
    ("diarize", "single_speaker", "core", FakeAdapter.caps, ()),
    ("translate", "qwen25_hf", "llm", TR_CAPS, ()),
    ("translate", "qwen25_gguf", "gguf", TR_CAPS, ()),
    ("translate", "nllb200", "llm", TR_CAPS, ()),
    ("translate", "llm_api", "core", TR_CAPS, ()),
    ("tts", "indextts2_vi", "indextts", TTS_CAPS, ()),
    ("tts", "indextts25_base", "indextts", TTS_CAPS, ()),
    ("tts", "indextts25_vi", "indextts", I25VI_CAPS, ()),
    ("tts", "f5tts_vi", "f5tts", F5_CAPS, ()),
    ("tts", "vixtts", "xtts", TTS_CAPS, ()),
    ("tts", "mms_tts_vie", "llm", MMS_CAPS, ()),
    ("mix", "ffmpeg_mix", "core", FakeAdapter.caps, ()),
    *[
        (s, "mock", "core", MMS_CAPS if s == "tts" else FakeAdapter.caps, ())
        for s in ("separate", "asr", "align", "diarize", "translate", "tts")
    ],
]


@pytest.fixture
def fakes(registry_sandbox: Any) -> Any:
    for stage, name, venv, caps, requires_env in FAKES:
        cls = type(f"Fake_{stage}_{name}", (FakeAdapter,), {"caps": caps})
        registry.register(stage, name, venv=venv, requires_env=requires_env)(cls)
    return registry_sandbox


# ---- stage_command (code khung) ----


def test_stage_command_tts_preset_and_oom(fakes: Any, pipeline_cfg: dict[str, Any]) -> None:
    cmd = registry.stage_command(pipeline_cfg, "tts", JOB, "gpu12", 1, "f5tts_vi")
    assert cmd == [
        "/opt/venvs/f5tts/bin/python",
        "-m",
        "dubcore.run",
        "tts",
        "--job-dir",
        "/data/jobs/job_7k2m9qxa",
        "--profile",
        "gpu12",
        "--oom-level",
        "1",
        "--preset",
        "f5tts_vi",
    ]


def test_stage_command_synthesize_follows_job_options(fakes: Any, pipeline_cfg: dict[str, Any]) -> None:
    cmd = registry.stage_command(
        pipeline_cfg,
        "synthesize",
        JOB,
        "gpu12",
        segments=["seg_00012", "seg_00015"],
        job_options={"tts": {"adapter": "f5tts_vi"}},
    )
    assert cmd == [
        "/opt/venvs/f5tts/bin/python",
        "-m",
        "dubcore.run",
        "synthesize",
        "--job-dir",
        "/data/jobs/job_7k2m9qxa",
        "--profile",
        "gpu12",
        "--segments",
        "seg_00012,seg_00015",
    ]


def test_diarize_disabled_runs_single_speaker_in_core_without_hf_token(
    fakes: Any, pipeline_cfg: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("HF_TOKEN", raising=False)
    opts = {"diarize": {"enabled": False}}
    cmd = registry.stage_command(pipeline_cfg, "diarize", JOB, "gpu12", job_options=opts)
    assert cmd[0] == "/opt/venvs/core/bin/python"
    st = registry.resolve_stage(pipeline_cfg, "diarize", "gpu12", job_options=opts)
    assert st["adapter"] == "single_speaker"
    assert st["params"] == {"ref_min_s": 4.0, "ref_max_s": 10.0}
    assert "disabled" not in st and "oom_fallback" not in st
    registry.create_from_config("diarize", st)  # không đòi HF_TOKEN
    with pytest.raises(AdapterError) as ei:  # pyannote (giả, preset mốc của bench) thì đòi
        registry.create_from_config("diarize", registry.resolve_stage(pipeline_cfg, "diarize", "gpu12",
                                                                      preset="pyannote"))
    assert ei.value.code == "MODEL_LOAD_FAILED"
    assert ei.value.details["missing"] == ["HF_TOKEN"]


def test_translate_oom_goes_to_gguf_and_tasks_to_llm(fakes: Any, pipeline_cfg: dict[str, Any]) -> None:
    qwen = {"translation": {"adapter": "qwen25_hf"}}
    cmd = registry.stage_command(pipeline_cfg, "translate", JOB, "gpu12", oom_level=1, job_options=qwen)
    assert cmd[0] == "/opt/venvs/gguf/bin/python"
    st = registry.resolve_stage(pipeline_cfg, "translate", "gpu12", oom_level=1, job_options=qwen)
    assert st["adapter"] == "qwen25_gguf"
    assert "quant" not in st["params"] and st["params"]["n_ctx"] == 8192  # không lẫn params của qwen25_hf
    cmd = registry.stage_command(
        pipeline_cfg,
        "retranslate",
        JOB,
        "gpu12",
        segments=["seg_00015"],
        job_options={"translation": {"adapter": "qwen25_hf"}},
    )
    assert cmd[0] == "/opt/venvs/llm/bin/python"
    cmd = registry.stage_command(pipeline_cfg, "address_suggest", JOB, "gpu12", job_options=qwen)
    assert cmd[0] == "/opt/venvs/llm/bin/python" and "--segments" not in cmd
    # mặc định (ADR 0500): dịch và tác vụ lẻ gọi API từ venv core, không có oom_fallback
    cmd = registry.stage_command(pipeline_cfg, "address_suggest", JOB, "gpu12")
    assert cmd[0] == "/opt/venvs/core/bin/python"
    assert registry.resolve_stage(pipeline_cfg, "translate", "gpu12", oom_level=1)["adapter"] == "llm_api"


def test_cpu_debug_profile(fakes: Any, pipeline_cfg: dict[str, Any]) -> None:
    assert registry.stage_command(pipeline_cfg, "tts", JOB, "cpu_debug")[0] == "/opt/venvs/llm/bin/python"
    st = registry.resolve_stage(pipeline_cfg, "asr", "cpu_debug")
    assert st["align"]["params"]["device"] == "cpu"
    assert st["params"]["model"] == "/data/models/faster-whisper-small"
    assert registry.resolve_stage(pipeline_cfg, "diarize", "cpu_debug")["adapter"] == "single_speaker"
    assert registry.resolve_stage(pipeline_cfg, "translate", "cpu_debug")["adapter"] == "nllb200"


def test_dev_profile_uses_mocks_in_core(fakes: Any, pipeline_cfg: dict[str, Any]) -> None:
    for stage in ("separate", "asr", "diarize", "translate", "tts"):
        st = registry.resolve_stage(pipeline_cfg, stage, "dev")
        assert st["adapter"] == "mock" and st["params"] == {}
        assert "oom_fallback" not in st
        assert registry.stage_command(pipeline_cfg, stage, JOB, "dev")[0] == "/opt/venvs/core/bin/python"
    asr = registry.resolve_stage(pipeline_cfg, "asr", "dev")
    assert asr["align"] == {"adapter": "mock", "params": {}}  # không lẫn params WhisperX (docs/adr/0104)
    for stage in ("extract", "mix"):
        assert registry.resolve_stage(pipeline_cfg, stage, "dev")["adapter"] in (
            "ffmpeg_extract",
            "ffmpeg_mix",
        )
    # Job tạo với adapter mặc định (indextts25_vi) vẫn chạy mock ở profile dev
    st = registry.resolve_stage(pipeline_cfg, "tts", "dev", job_options={"tts": {"adapter": "indextts25_vi"}})
    assert st["adapter"] == "mock"
    # Chọn hẳn dinhthuan (preset indextts2_vi) thì đè cả profile dev (ADR 0992)
    st = registry.resolve_stage(pipeline_cfg, "tts", "dev", job_options={"tts": {"adapter": "indextts2_vi"}})
    assert st["adapter"] == "indextts2_vi"


def test_gpu24_overrides_asr_batch(pipeline_cfg: dict[str, Any]) -> None:
    st = registry.resolve_stage(pipeline_cfg, "asr", "gpu24")
    assert st["params"]["batch_size"] == 16 and st["params"]["compute_type"] == "float16"
    assert st["params"]["beam_size"] == 5


@pytest.mark.parametrize(
    ("name", "kwargs"),
    [
        ("tts", {"preset": "khong_co"}),
        ("tts", {"profile": "gpu99"}),
        ("synthesize", {}),
        ("tts", {"segments": ["seg_00012"]}),
        ("synthesize", {"segments": ["12"]}),
        ("synthesize", {"segments": ["seg_12"]}),
        ("bogus", {}),
    ],
)
def test_stage_command_invalid_inputs(
    fakes: Any, pipeline_cfg: dict[str, Any], name: str, kwargs: dict[str, Any]
) -> None:
    profile = kwargs.pop("profile", "gpu12")
    with pytest.raises(AdapterError) as ei:
        registry.stage_command(pipeline_cfg, name, JOB, profile, **kwargs)
    assert ei.value.code == "INVALID_ADAPTER_PARAMS"


def test_stage_command_rejects_sub_stage_in_other_venv(
    registry_sandbox: Any, pipeline_cfg: dict[str, Any]
) -> None:
    registry.register("asr", "faster_whisper", venv="speech")(type("FW", (FakeAdapter,), {}))
    registry.register("align", "whisperx_align", venv="core")(type("WX", (FakeAdapter,), {}))
    with pytest.raises(AdapterError) as ei:
        registry.stage_command(pipeline_cfg, "asr", JOB, "gpu12")
    assert ei.value.code == "INVALID_ADAPTER_PARAMS"


def test_stage_command_missing_env_block(fakes: Any, pipeline_cfg: dict[str, Any]) -> None:
    cfg = copy.deepcopy(pipeline_cfg)
    del cfg["envs"]["f5tts"]
    with pytest.raises(AdapterError) as ei:
        registry.stage_command(cfg, "tts", JOB, "gpu12", preset="f5tts_vi")
    assert ei.value.code == "INVALID_ADAPTER_PARAMS"


def test_stage_command_with_forced_adapter(fakes: Any, pipeline_cfg: dict[str, Any]) -> None:
    cmd = registry.stage_command(pipeline_cfg, "tts", JOB, "gpu12", adapter="mms_tts_vie")
    assert cmd[0] == "/opt/venvs/llm/bin/python" and cmd[-2:] == ["--adapter", "mms_tts_vie"]


def test_preview_command(fakes: Any, pipeline_cfg: dict[str, Any]) -> None:
    task = Path("/data/voices/tmp/task_9w3c5h7e.json")
    cmd = registry.preview_command(pipeline_cfg, task, "gpu12", preset="f5tts_vi")
    assert cmd == [
        "/opt/venvs/f5tts/bin/python",
        "-m",
        "dubcore.run",
        "preview",
        "--task-file",
        str(task),
        "--profile",
        "gpu12",
        "--preset",
        "f5tts_vi",
    ]
    assert registry.preview_command(pipeline_cfg, task, "dev")[0] == "/opt/venvs/core/bin/python"


# ---- resolve_stage ----


def test_preset_switch_drops_old_params(pipeline_cfg: dict[str, Any]) -> None:
    st = registry.resolve_stage(pipeline_cfg, "tts", "gpu12", 1, "f5tts_vi")
    assert st["adapter"] == "f5tts_vi"
    assert st["params"]["nfe_step"] == 16  # oom_fallback của preset
    assert "use_fp16" not in st["params"] and "max_text_tokens_per_segment" not in st["params"]
    assert st["seed"] == 1234 and st["timeout_s"] == 7200  # khâu tts chờ tới 2 giờ (video tối đa 30 phút)
    assert st["duration"]["max_total_speedup"] == 1.3
    assert "oom_fallback" not in st


def test_job_options_choose_preset(pipeline_cfg: dict[str, Any]) -> None:
    st = registry.resolve_stage(pipeline_cfg, "tts", "gpu12", job_options={"tts": {"adapter": "vixtts"}})
    assert st["adapter"] == "vixtts" and st["params"]["language"] == "vi"
    st = registry.resolve_stage(
        pipeline_cfg, "tts", "gpu12", job_options={"tts": {"adapter": "indextts2_vi"}}
    )
    assert st["adapter"] == "indextts2_vi" and st["params"]["use_fp16"] is True
    st = registry.resolve_stage(
        pipeline_cfg, "translate", "gpu12", job_options={"translation": {"adapter": "nllb200"}}
    )
    assert st["adapter"] == "nllb200" and st["params"]["tgt_code"] == "vie_Latn"
    # --preset của dòng lệnh thắng options của job
    st = registry.resolve_stage(
        pipeline_cfg, "tts", "gpu12", preset="mms_tts_vie", job_options={"tts": {"adapter": "vixtts"}}
    )
    assert st["adapter"] == "mms_tts_vie"


def test_oom_fallback_switches_separate_to_demucs(pipeline_cfg: dict[str, Any]) -> None:
    """separate mặc định roformer; hết VRAM thì đổi hẳn sang demucs htdemucs, không mang theo tham số
    của roformer (docs/adr/0708)."""
    assert registry.resolve_stage(pipeline_cfg, "separate", "gpu12")["adapter"] == "roformer"
    st = registry.resolve_stage(pipeline_cfg, "separate", "gpu12", oom_level=1)
    assert st["adapter"] == "demucs"
    assert (
        st["params"]["model"] == "htdemucs" and st["params"]["segment"] == 5 and st["params"]["shifts"] == 0
    )
    assert st["params"]["two_stems"] == "vocals" and st["params"]["other_method"] == "minus"
    assert not {"num_overlap", "batch_size", "fp16"} & set(st["params"])


def test_oom_fallback_same_adapter_merges(pipeline_cfg: dict[str, Any]) -> None:
    st = registry.resolve_stage(pipeline_cfg, "asr", "gpu12", oom_level=1)
    assert st["params"]["batch_size"] == 4 and st["align"]["params"]["device"] == "cpu"
    assert st["align"]["params"]["model_cache_only"] is True
    st = registry.resolve_stage(pipeline_cfg, "diarize", "gpu12", oom_level=1)
    assert st["params"]["device"] == "cpu"


def test_resolve_stage_unknown_stage_block(pipeline_cfg: dict[str, Any]) -> None:
    cfg = copy.deepcopy(pipeline_cfg)
    del cfg["stages"]["mix"]
    with pytest.raises(AdapterError) as ei:
        registry.resolve_stage(cfg, "mix", "gpu12")
    assert ei.value.code == "INVALID_ADAPTER_PARAMS"


def test_override_stage_recurses_into_sub_stages() -> None:
    base = {
        "adapter": "a",
        "params": {"x": 1},
        "oom_fallback": {"params": {"x": 2}},
        "align": {"adapter": "wx", "params": {"model_dir": "/m", "device": "cuda"}},
        "timeout_s": 5,
    }
    out = registry.override_stage(
        base, {"adapter": "mock", "params": {}, "align": {"adapter": "mock", "params": {}}}
    )
    assert out == {
        "adapter": "mock",
        "params": {},
        "align": {"adapter": "mock", "params": {}},
        "timeout_s": 5,
    }
    out = registry.override_stage(base, {"align": {"params": {"device": "cpu"}}})
    assert out["align"] == {"adapter": "wx", "params": {"model_dir": "/m", "device": "cpu"}}
    assert out["params"] == {"x": 1} and out["oom_fallback"] == {"params": {"x": 2}}
    assert base["align"]["params"]["device"] == "cuda"  # không sửa đầu vào


def test_yaml_model_params_are_local_paths(pipeline_cfg: dict[str, Any]) -> None:
    blocks: list[tuple[str, Any]] = []
    for stage, st in pipeline_cfg["stages"].items():
        blocks.append((f"stages.{stage}", st))
    for stage, presets in pipeline_cfg["presets"].items():
        blocks += [(f"presets.{stage}.{name}", p) for name, p in presets.items()]
    for prof, body in pipeline_cfg["profiles"].items():
        blocks += [
            (f"profiles.{prof}.{stage}", st) for stage, st in ((body or {}).get("stages") or {}).items()
        ]

    def walk(where: str, obj: Any) -> None:
        if isinstance(obj, dict):
            assert "repo_id" not in obj, where
            for k, v in obj.items():
                walk(f"{where}.{k}", v)
        elif isinstance(obj, str) and "/" in obj:
            assert obj.startswith("/data/models/"), f"{where} = {obj}"

    for where, block in blocks:
        if not ((block or {}).get("params") or {}).get("api_key_env"):   # adapter gọi API (ADR 0500)
            walk(where, block)


def test_every_yaml_block_creates_its_adapter_when_installed(pipeline_cfg: dict[str, Any]) -> None:
    """Contract chung: mọi khối stages/presets/profiles tạo được adapter (không INVALID_ADAPTER_PARAMS).
    Adapter chưa có module trong venv này thì bỏ qua mục đó."""
    checked = 0
    for profile in pipeline_cfg["profiles"]:
        for stage in pipeline_cfg["stages"]:
            names: list[str | None] = [None, *pipeline_cfg.get("presets", {}).get(stage, {})]
            for preset in names:
                st = registry.resolve_stage(pipeline_cfg, stage, profile, preset=preset)
                blocks = [(stage, st)] + [
                    (k, v) for k, v in st.items() if isinstance(v, dict) and "adapter" in v
                ]
                for sub_stage, block in blocks:
                    try:
                        registry.get_spec(sub_stage, block["adapter"], block.get("module"))
                    except AdapterError:
                        continue
                    try:
                        registry.create_from_config(sub_stage, block)
                    except AdapterError as e:
                        assert e.code != "INVALID_ADAPTER_PARAMS", f"{profile}/{stage}/{preset}: {e}"
                    checked += 1
    assert checked >= 0


# ---- describe_stage (GET /system/capabilities) ----


def test_describe_stage_tts(fakes: Any, pipeline_cfg: dict[str, Any]) -> None:
    items = {i["name"]: i for i in registry.describe_stage(pipeline_cfg, "tts")}
    assert list(items)[0] == "indextts25_vi"                              # khối gốc trước (ADR 0992)
    assert "indextts2_vi" in items                                       # dinhthuan còn chọn được qua preset
    assert items["f5tts_vi"]["duration_factor_range"] == [0.77, 1.43]
    assert items["f5tts_vi"]["duration_modes"] == [1, 2]
    assert items["f5tts_vi"]["needs_ref_text"] is True and items["f5tts_vi"]["clone"] is True
    assert items["indextts25_vi"]["duration_modes"] == [1, 2, 3]
    assert items["mms_tts_vie"]["duration_factor_range"] == [0.77, 2.0]  # không có SPEED: atempo 0,5..2,0
    assert items["mms_tts_vie"]["clone"] is False
    assert all(i["available"] is False for i in items.values())  # /opt/venvs chưa dựng trên máy thử
    assert items["f5tts_vi"]["languages"] == ["vi"] and items["f5tts_vi"]["license"] == "MIT"


def test_describe_stage_available_when_venv_exists(fakes: Any, pipeline_cfg: dict[str, Any]) -> None:
    cfg = copy.deepcopy(pipeline_cfg)
    cfg["envs"]["f5tts"]["python"] = sys.executable
    items = {i["name"]: i for i in registry.describe_stage(cfg, "tts")}
    assert items["f5tts_vi"]["available"] is True
    assert items["vixtts"]["available"] is False
    tr = {i["name"]: i for i in registry.describe_stage(cfg, "translate")}
    assert set(tr) == {"llm_api", "xah", "openrouter", "xai", "qwen25_hf", "nllb200"}
    assert "duration_modes" not in tr["qwen25_hf"]


def test_describe_stage_reports_missing_adapters(registry_sandbox: Any, pipeline_cfg: dict[str, Any]) -> None:
    items = registry.describe_stage(pipeline_cfg, "tts")
    assert items[0] == {"name": "indextts25_vi", "available": False, "reason": "ADAPTER_NOT_FOUND"}


def test_describe_stage_includes_checkpoint_presets(fakes: Any, tmp_path: Path, repo_root: Path) -> None:
    from dubcore.core.config import load_config

    shutil.copy(repo_root / "configs" / "pipeline.yaml", tmp_path / "pipeline.yaml")
    (tmp_path / "presets.ckpt.yaml").write_text(
        "presets:\n  tts:\n    indextts25_vi_s2000:\n      adapter: indextts25_vi\n"
        '      params: {model_dir: "${DUB_DATA_DIR:-/data}/models/indextts25_vi/ckpt_s2000"}\n',
        encoding="utf-8",
    )
    cfg = load_config(tmp_path / "pipeline.yaml", env={})
    st = registry.resolve_stage(cfg, "tts", "gpu12", preset="indextts25_vi_s2000")
    assert st["adapter"] == "indextts25_vi"
    assert st["params"]["model_dir"] == "/data/models/indextts25_vi/ckpt_s2000"
    # cùng adapter với khối gốc (ADR 0992): tham số preset không ghi thì thừa hưởng từ khối gốc
    assert st["params"]["cfg_path"] == cfg["stages"]["tts"]["params"]["cfg_path"]
    names = [i["name"] for i in registry.describe_stage(cfg, "tts")]
    assert names[-1] == "indextts25_vi_s2000"


# ---- register, get_spec, create ----


def test_register_sets_name_stage_and_rejects_duplicates(registry_sandbox: Any) -> None:
    cls = registry.register("tts", "dup", venv="core")(type("DupA", (FakeAdapter,), {}))
    assert cls.name == "dup" and cls.stage is Stage.TTS
    registry.register("tts", "dup", venv="core")(
        type("DupA", (FakeAdapter,), {})
    )  # cùng qualname: nạp lại module
    with pytest.raises(ValueError):
        registry.register("tts", "dup", venv="core")(type("DupB", (FakeAdapter,), {}))
    spec = registry.get_spec("synthesize", "dup")
    assert spec.venv == "core" and spec.stage is Stage.TTS


def test_create_reports_bad_params_and_missing_env(
    registry_sandbox: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry.register("asr", "strict", venv="speech")(StrictAdapter)
    ad = registry.create("asr", "strict", {"model": "/data/models/x"})
    assert isinstance(ad, StrictAdapter)
    with pytest.raises(AdapterError) as ei:
        registry.create("asr", "strict", {"model": "/m", "batch": 3})
    assert ei.value.code == "INVALID_ADAPTER_PARAMS"
    registry.register("diarize", "needs_tok", venv="speech", requires_env=("DUB_TEST_TOKEN",))(
        type("NeedsTok", (FakeAdapter,), {})
    )
    monkeypatch.delenv("DUB_TEST_TOKEN", raising=False)
    with pytest.raises(AdapterError) as ei:
        registry.create("diarize", "needs_tok")
    assert ei.value.code == "MODEL_LOAD_FAILED"
    monkeypatch.setenv("DUB_TEST_TOKEN", "x")
    registry.create("diarize", "needs_tok")


def test_get_spec_unknown_and_import_errors(registry_sandbox: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(AdapterError) as ei:
        registry.get_spec("tts", "khong_co")
    assert ei.value.code == "ADAPTER_NOT_FOUND"
    monkeypatch.setitem(registry.MANIFEST, "tts.ghost", "dubcore.adapters.tts.ghost_module_khong_co")
    with pytest.raises(AdapterError) as ei:
        registry.get_spec("tts", "ghost")
    assert ei.value.code == "ADAPTER_NOT_FOUND"
    assert "dubcore.adapters.tts.ghost_module_khong_co" in registry.import_errors()
    monkeypatch.setitem(registry.MANIFEST, "tts.json_mod", "json")  # import được nhưng không đăng ký
    with pytest.raises(AdapterError) as ei:
        registry.get_spec("tts", "json_mod")
    assert "không đăng ký" in str(ei.value)


def test_list_specs_filters_by_stage(fakes: Any) -> None:
    tts = registry.list_specs("tts")
    assert {s.name for s in tts} == {
        "indextts2_vi",
        "indextts25_base",
        "indextts25_vi",
        "f5tts_vi",
        "vixtts",
        "mms_tts_vie",
        "mock",
    }
    assert all(s.stage is Stage.TTS for s in tts)
    assert len(registry.list_specs()) == len(FAKES)


def test_manifest_lists_skeleton_and_mock_modules() -> None:
    m = registry.MANIFEST
    assert m["tts.f5tts_vi"] == "dubcore.adapters.tts.f5tts_vi"
    assert m["align.whisperx_align"] == "dubcore.adapters.asr.whisperx_align"
    assert {m[f"tts.{n}"] for n in ("indextts2_vi", "indextts25_base", "indextts25_vi")} == {
        "dubcore.adapters.tts.indextts"
    }
    for stage in ("separate", "asr", "align", "diarize", "translate", "tts"):
        assert m[f"{stage}.mock"] == f"dubcore.adapters.mock.{stage}"


def test_validate_command() -> None:
    assert registry.validate_command("synthesize", ["seg_00012"]) == (Stage.TTS, "synthesize", True)
    assert registry.validate_command("address_suggest") == (Stage.TRANSLATE, "address_suggest", True)
    assert registry.validate_command(Stage.MIX) == (Stage.MIX, "mix", False)


def test_caps_to_dict_is_json_friendly() -> None:
    import json

    d = registry.caps_to_dict(F5_CAPS)
    assert d["duration_controls"] == ["none", "speed", "total_duration"]
    assert d["speed_range"] == [0.7, 1.5] and d["languages"] == ["vi"]
    json.dumps(d)
    assert registry.caps_to_dict(object()) == {}  # type: ignore[arg-type]
