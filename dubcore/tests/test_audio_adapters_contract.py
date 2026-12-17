"""Kiểm thử chung cho các adapter của khâu âm thanh và mix (mục "Kiểm thử chung cho mọi adapter"):
import nhẹ, đăng ký đúng, capabilities hợp lệ, vòng đời load/unload, tham số sai báo INVALID_ADAPTER_PARAMS,
mọi khối YAML tạo được adapter."""

from __future__ import annotations

import re
import subprocess
import sys
from typing import Any

import pytest

from dubcore.core import registry
from dubcore.core.interfaces import (
    ASR,
    AdapterError,
    Aligner,
    Diarizer,
    Extractor,
    Mixer,
    Separator,
    Stage,
)

ADAPTERS: list[tuple[str, str, Any, bool]] = [   # (khâu, tên, Protocol, adapter ra audio)
    ("extract", "ffmpeg_extract", Extractor, True),
    ("separate", "mock", Separator, True),
    ("asr", "mock", ASR, False),
    ("align", "mock", Aligner, False),
    ("diarize", "mock", Diarizer, False),
    ("diarize", "single_speaker", Diarizer, False),
    ("mix", "ffmpeg_mix", Mixer, True),
]
ISO_639_1 = re.compile(r"^[a-z]{2}$")


@pytest.mark.parametrize("stage,name,proto,audio_out", ADAPTERS)
def test_registration_and_capabilities(stage: str, name: str, proto: Any, audio_out: bool,
                                       pipeline_cfg: dict[str, Any]) -> None:
    spec = registry.get_spec(stage, name)
    assert spec.venv == "core" and spec.venv in pipeline_cfg["envs"]
    assert spec.cls.name == name and spec.cls.stage is Stage(stage)
    adapter = registry.create(stage, name, {})
    assert isinstance(adapter, proto)
    caps = adapter.capabilities
    assert caps.languages and all(ISO_639_1.match(lang) for lang in caps.languages)
    assert not caps.needs_gpu and caps.vram_gb == 0.0 and caps.license.strip()
    if audio_out:
        assert caps.sample_rate and caps.sample_rate > 0
    with pytest.raises(AdapterError) as ei:
        registry.create(stage, name, {"tham_so_khong_co": 1})
    assert ei.value.code == "INVALID_ADAPTER_PARAMS"


@pytest.mark.parametrize("stage,name,proto,audio_out", ADAPTERS)
def test_lifecycle(stage: str, name: str, proto: Any, audio_out: bool) -> None:
    adapter: Any = registry.create(stage, name, {})
    adapter.load()
    adapter.load()            # nạp hai lần không lỗi
    adapter.unload()
    adapter.load()            # unload rồi load lại vẫn chạy
    adapter.unload()
    with adapter as same:     # dùng được với with
        assert same is adapter


@pytest.mark.parametrize("module", sorted({registry.MANIFEST[f"{s}.{n}"] for s, n, _, _ in ADAPTERS}))
def test_import_is_light(module: str) -> None:
    code = (f"import sys, importlib; importlib.import_module({module!r}); "
            "heavy = [m for m in ('torch', 'transformers', 'demucs', 'pyannote', 'faster_whisper', "
            "'whisperx') if m in sys.modules]; assert not heavy, heavy")
    subprocess.run([sys.executable, "-c", code], check=True)


def test_every_yaml_block_for_these_adapters_creates_them(pipeline_cfg: dict[str, Any]) -> None:
    mine = {(s, n) for s, n, _, _ in ADAPTERS}
    checked = set()
    for profile in pipeline_cfg["profiles"]:
        for stage in ("extract", "separate", "asr", "diarize", "mix"):
            for options in (None, {"diarize": {"enabled": False}}):
                st = registry.resolve_stage(pipeline_cfg, stage, profile, job_options=options)
                blocks = [(stage, st)] + [(k, v) for k, v in st.items()
                                          if isinstance(v, dict) and "adapter" in v]
                for sub, block in blocks:
                    if (sub, block["adapter"]) in mine:
                        registry.create_from_config(sub, block)
                        checked.add((sub, block["adapter"]))
    assert checked == mine


def test_diarize_disabled_selects_single_speaker_in_core(pipeline_cfg: dict[str, Any]) -> None:
    from pathlib import Path

    cmd = registry.stage_command(pipeline_cfg, "diarize", Path("/data/jobs/job_7k2m9qxa"), "gpu12",
                                 job_options={"diarize": {"enabled": False}})
    assert cmd[0] == pipeline_cfg["envs"]["core"]["python"]
    st = registry.resolve_stage(pipeline_cfg, "diarize", "gpu12", job_options={"diarize": {"enabled": False}})
    assert st["adapter"] == "single_speaker" and st["params"] == {"ref_min_s": 4.0, "ref_max_s": 10.0}
