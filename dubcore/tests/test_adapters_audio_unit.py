"""Kiểm thử đơn vị cho năm adapter âm thanh thật (separate.demucs, separate.roformer,
asr.faster_whisper, align.whisperx_align, diarize.pyannote) chạy được trong venv core, không cần torch
hay model: import nhẹ, đăng ký, kiểm tham số, capabilities, mọi khối YAML, lỗi có mã khi thiếu model,
và các hàm thuần (chia khối Demucs, cửa sổ RoFormer, độ tin cậy, lọc câu ảo giác, gom từ tiếng Trung,
lượt nói exclusive). Chạy model thật: test_adapters_audio_models.py."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from dubcore.core import registry
from dubcore.core.interfaces import (
    ADAPTER_TO_STAGE,
    ASR,
    AdapterError,
    Aligner,
    Diarizer,
    Separator,
    SpeakerTurn,
    Stage,
    Word,
)

KEYS: list[tuple[str, str, Any, str]] = [   # (khâu, tên, Protocol, venv)
    ("separate", "demucs", Separator, "demucs"),
    ("separate", "roformer", Separator, "demucs"),
    ("asr", "faster_whisper", ASR, "speech"),
    ("align", "whisperx_align", Aligner, "speech"),
    ("diarize", "pyannote", Diarizer, "speech"),
]
HEAVY = ("torch", "torchaudio", "demucs", "msst_roformer", "librosa", "faster_whisper", "ctranslate2",
         "whisperx", "pyannote", "jieba", "transformers")


@pytest.mark.parametrize("stage,name", [(k[0], k[1]) for k in KEYS])
def test_import_is_light(stage: str, name: str) -> None:
    """Import module adapter (venv core) không kéo thư viện nặng; tạo adapter chưa nạp gì."""
    module = registry.MANIFEST[f"{stage}.{name}"]
    code = (f"import sys, importlib; importlib.import_module({module!r});"
            f"from dubcore.core import registry; registry.create({stage!r}, {name!r}, {{}});"
            f"bad = [m for m in {HEAVY!r} if m in sys.modules]; print(bad); sys.exit(1 if bad else 0)")
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stdout + proc.stderr


@pytest.mark.parametrize("stage,name,proto,venv", KEYS)
def test_registration_and_capabilities(stage: str, name: str, proto: Any, venv: str,
                                       pipeline_cfg: dict[str, Any]) -> None:
    spec = registry.get_spec(stage, name)
    assert spec.venv == venv and venv in pipeline_cfg["envs"]
    assert spec.requires_env == ()            # không đòi HF_TOKEN lúc chạy (docs/adr/0704)
    assert spec.cls.name == name and spec.cls.stage is Stage(stage)
    for device in ("cuda", "cpu"):
        adapter = registry.create(stage, name, {"device": device})
        assert isinstance(adapter, proto)
        caps = adapter.capabilities
        assert caps.languages == frozenset({"en", "zh"})
        assert caps.license.strip()
        assert caps.needs_gpu is (device == "cuda")
        assert (caps.vram_gb > 0) is caps.needs_gpu
    if stage == "separate":
        assert registry.create(stage, name, {}).capabilities.sample_rate == 44_100


@pytest.mark.parametrize("stage,name,bad", [
    ("separate", "demucs", {"model": "mdx_extra"}),
    ("separate", "demucs", {"two_stems": "drums"}),
    ("separate", "demucs", {"segment": 9}),
    ("separate", "demucs", {"shifts": -1}),
    ("separate", "demucs", {"other_method": "none"}),
    ("separate", "demucs", {"device": "tpu"}),
    ("separate", "roformer", {"model": "htdemucs_ft"}),
    ("separate", "roformer", {"device": "tpu"}),
    ("separate", "roformer", {"num_overlap": 1}),
    ("separate", "roformer", {"num_overlap": 2.0}),
    ("separate", "roformer", {"batch_size": 0}),
    ("separate", "roformer", {"fp16": "yes"}),
    ("separate", "roformer", {"other_method": "minus"}),
    ("asr", "faster_whisper", {"compute_type": "int3"}),
    ("asr", "faster_whisper", {"batch_size": 0}),
    ("asr", "faster_whisper", {"vad_filter": "yes"}),
    ("asr", "faster_whisper", {"device": "mps"}),
    ("align", "whisperx_align", {"interpolate_method": "cubic"}),
    ("align", "whisperx_align", {"model_cache_only": "true"}),
    ("diarize", "pyannote", {"ref_min_s": 12.0, "ref_max_s": 10.0}),
    ("diarize", "pyannote", {"exclusive": 1}),
    ("diarize", "pyannote", {"ref_min_confidence": 1.5}),
    ("diarize", "pyannote", {"tham_so_khong_co": 1}),
    *[(st, nm, {"cpu_threads": bad}) for st, nm, _p, _v in KEYS for bad in (0, -2, "4", True, 2.0)],
])
def test_bad_params_are_invalid_adapter_params(stage: str, name: str, bad: dict[str, Any]) -> None:
    with pytest.raises(AdapterError) as ei:
        registry.create(stage, name, bad)
    assert ei.value.code == "INVALID_ADAPTER_PARAMS"


def _blocks_for(cfg: dict[str, Any], stage: str, adapter: str) -> list[dict[str, Any]]:
    """Khối cuối của mọi profile × oom, kể cả preset của khâu (presets.diarize.pyannote là mốc bench)."""
    out = []
    key = stage if stage != "align" else "asr"
    presets = [None, *sorted((cfg.get("presets") or {}).get(key) or {})]
    for profile in cfg["profiles"]:
        for oom in (0, 1):
            for preset in presets:
                st = registry.resolve_stage(cfg, key, profile, oom, preset)
                block = st.get("align") if stage == "align" else st
                if isinstance(block, dict) and block.get("adapter") == adapter:
                    out.append(block)
    return out


@pytest.mark.parametrize("stage,name", [(k[0], k[1]) for k in KEYS])
def test_every_yaml_block_creates_adapter(stage: str, name: str, pipeline_cfg: dict[str, Any]) -> None:
    """Mọi profile (kể cả oom_fallback) chọn adapter này đều tạo được; model nằm dưới /data/models."""
    blocks = _blocks_for(pipeline_cfg, stage, name)
    assert blocks, f"không có khối YAML nào chọn {stage}.{name}"
    for block in blocks:
        adapter = registry.create_from_config(stage, block)
        for key in ("model", "repo", "model_dir"):
            value = (block.get("params") or {}).get(key)
            if isinstance(value, str) and "/" in value:
                assert value.startswith("/data/models/"), (key, value)
        assert adapter.capabilities.languages


def test_profiles_select_expected_params(pipeline_cfg: dict[str, Any]) -> None:
    sep = registry.resolve_stage(pipeline_cfg, "separate", "gpu12", 1)
    assert sep["adapter"] == "demucs"
    assert (sep["params"]["model"], sep["params"]["segment"], sep["params"]["shifts"]) == ("htdemucs", 5, 0)
    gpu = registry.resolve_stage(pipeline_cfg, "separate", "gpu12")
    assert gpu["adapter"] == "roformer"
    assert (gpu["params"]["model"], gpu["params"]["num_overlap"], gpu["params"]["fp16"]) == (
        "bs_roformer_viperx_1297", 2, True)
    assert "cpu_threads" not in gpu["params"]      # GPU: torch giữ số luồng mặc định
    sep_cpu = registry.resolve_stage(pipeline_cfg, "separate", "cpu_debug")
    assert sep_cpu["adapter"] == "demucs"          # RoFormer trên CPU chậm hơn thời gian thực 3-4 lần
    assert (sep_cpu["params"]["model"], sep_cpu["params"]["device"], sep_cpu["params"]["cpu_threads"]) == (
        "htdemucs", "cpu", 4)
    asr = registry.resolve_stage(pipeline_cfg, "asr", "cpu_debug")
    assert asr["params"]["model"].endswith("faster-whisper-small")
    assert (asr["params"]["compute_type"], asr["params"]["device"]) == ("int8", "cpu")
    assert asr["params"]["cpu_threads"] == 4 and asr["align"]["params"]["cpu_threads"] == 4
    assert asr["align"]["params"]["device"] == "cpu"
    gpu_asr = registry.resolve_stage(pipeline_cfg, "asr", "gpu12")["params"]
    assert (gpu_asr["compute_type"], gpu_asr["batch_size"], gpu_asr["beam_size"]) == ("int8_float16", 8, 5)
    assert gpu_asr["vad_filter"] is True and gpu_asr["word_timestamps"] is True
    big = registry.resolve_stage(pipeline_cfg, "asr", "gpu24")["params"]
    assert (big["compute_type"], big["batch_size"]) == ("float16", 16)
    oom = registry.resolve_stage(pipeline_cfg, "asr", "gpu12", 1)
    assert oom["params"]["batch_size"] == 4 and oom["align"]["params"]["device"] == "cpu"
    dia = registry.resolve_stage(pipeline_cfg, "diarize", "gpu12", 1)
    assert dia["adapter"] == "moss" and dia["params"]["device"] == "cpu"   # ADR 1005
    old = registry.resolve_stage(pipeline_cfg, "diarize", "gpu12", 1, "pyannote")
    assert old["adapter"] == "pyannote" and old["params"]["device"] == "cpu"
    off = registry.resolve_stage(pipeline_cfg, "diarize", "gpu12",
                                 job_options={"diarize": {"enabled": False}})
    assert off["adapter"] == "single_speaker"


@pytest.mark.parametrize("stage,name,key", [
    ("separate", "demucs", "repo"),
    ("separate", "roformer", "repo"),
    ("asr", "faster_whisper", "model"),
    ("align", "whisperx_align", "model_dir"),
    ("diarize", "pyannote", "model"),
])
def test_missing_model_is_model_load_failed(stage: str, name: str, key: str, tmp_path: Path) -> None:
    """Thư mục model không có: load() báo MODEL_LOAD_FAILED trước khi import thư viện nặng (không tải
    ngầm)."""
    adapter = registry.create(stage, name, {key: str(tmp_path / "khong_co"), "device": "cpu"})
    with pytest.raises(AdapterError) as ei:
        adapter.load()
    assert ei.value.code == "MODEL_LOAD_FAILED"
    adapter.unload()


def test_whisperx_partial_model_dir(tmp_path: Path) -> None:
    """model_dir có thư mục nhưng không có model của ngôn ngữ nào: MODEL_LOAD_FAILED."""
    (tmp_path / "rong").mkdir()
    params = {"model_dir": str(tmp_path / "rong"), "device": "cpu"}
    adapter = registry.create("align", "whisperx_align", params)
    with pytest.raises(AdapterError) as ei:
        adapter.load()
    assert ei.value.code == "MODEL_LOAD_FAILED"


@pytest.mark.parametrize("stage,name,call", [
    ("separate", "demucs", lambda a, p: a.separate(p, p.parent, lambda *_: None)),
    ("separate", "roformer", lambda a, p: a.separate(p, p.parent, lambda *_: None)),
    ("asr", "faster_whisper", lambda a, p: a.transcribe(p, None, lambda *_: None)),
    ("align", "whisperx_align", lambda a, p: a.align(p, [], "en", lambda *_: None)),
    ("diarize", "pyannote", lambda a, p: a.diarize(p, None, None, lambda *_: None)),
])
def test_use_before_load_is_model_not_loaded(stage: str, name: str, call: Any, tmp_path: Path) -> None:
    adapter = registry.create(stage, name, {"device": "cpu"})
    with pytest.raises(AdapterError) as ei:
        call(adapter, tmp_path / "a.wav")
    assert ei.value.code == "MODEL_NOT_LOADED"


def test_adapter_codes_are_mapped() -> None:
    """Mọi mã AdapterError("<MÃ>") trong bốn module đều có trong ADAPTER_TO_STAGE."""
    import re

    root = Path(__file__).resolve().parents[1] / "dubcore" / "adapters"
    files = [root / "separate" / "demucs.py", root / "separate" / "roformer.py",
             root / "asr" / "faster_whisper.py",
             root / "asr" / "whisperx_align.py", root / "diarize" / "pyannote.py"]
    codes = set()
    for f in files:
        codes |= set(re.findall(r'AdapterError\(\s*"([A-Z_]+)"', f.read_text(encoding="utf-8")))
    assert codes and codes <= set(ADAPTER_TO_STAGE), codes - set(ADAPTER_TO_STAGE)


# ---- roformer: cửa sổ, đoạn và cấu hình MSST ----

def test_roformer_window_and_chunks_cover_signal() -> None:
    """Cửa sổ dốc đúng fade mẫu ở hai mép; các đoạn bước chunk // num_overlap phủ hết tín hiệu."""
    from dubcore.adapters.separate.roformer import chunk_starts, window

    w = window(10, 3)
    assert np.allclose(w, [0, 0.5, 1, 1, 1, 1, 1, 1, 0.5, 0])
    assert chunk_starts(0, 8, 4) == []
    starts = chunk_starts(30, 8, 4)
    assert starts[0] == 0 and starts[-1] + 8 >= 30 and all(b - a == 4 for a, b in zip(starts, starts[1:]))


def test_roformer_reads_msst_yaml_with_tuples(tmp_path: Path) -> None:
    """YAML của MSST có thẻ !!python/tuple: đọc được mà không mở loader không an toàn; thiếu khối model thì
    lỗi."""
    from dubcore.adapters.separate.roformer import _read_config

    good = tmp_path / "m.yaml"
    good.write_text("audio: {chunk_size: 352800, sample_rate: 44100}\nmodel:\n  dim: 8\n"
                    "  freqs_per_bands: !!python/tuple\n  - 2\n  - 4\n", encoding="utf-8")
    cfg = _read_config(good)
    assert cfg["model"]["freqs_per_bands"] == (2, 4) and cfg["audio"]["chunk_size"] == 352800
    evil = tmp_path / "evil.yaml"
    evil.write_text("audio: {}\nmodel: !!python/object/apply:os.system ['true']\n", encoding="utf-8")
    import yaml

    with pytest.raises(yaml.constructor.ConstructorError):
        _read_config(evil)
    bad = tmp_path / "bad.yaml"
    bad.write_text("audio: {}\n", encoding="utf-8")
    with pytest.raises(AdapterError) as ei2:
        _read_config(bad)
    assert ei2.value.code == "MODEL_LOAD_FAILED"


def test_roformer_missing_ckpt_is_model_load_failed(tmp_path: Path) -> None:
    """Có YAML nhưng thiếu .ckpt: MODEL_LOAD_FAILED trước khi import torch."""
    (tmp_path / "bs_roformer_viperx_1297.yaml").write_text("audio: {}\nmodel: {}\n", encoding="utf-8")
    adapter = registry.create("separate", "roformer", {"repo": str(tmp_path), "device": "cpu"})
    with pytest.raises(AdapterError) as ei:
        adapter.load()
    assert ei.value.code == "MODEL_LOAD_FAILED" and "bs_roformer_viperx_1297.ckpt" in str(ei.value)


# ---- demucs: chia khối và trộn chéo ----

@pytest.mark.parametrize("frames", [1, 10, 44_100 * 5, 44_100 * 120, 44_100 * 121, 44_100 * 240 + 7,
                                    44_100 * 250])
def test_demucs_block_weights_sum_to_one(frames: int) -> None:
    from dubcore.adapters.separate.demucs import CONTEXT_S, XFADE_S, block_plan, fade_weights

    sr = 44_100
    plan = block_plan(frames, sr)
    half = int(round(XFADE_S * sr / 2))
    total = np.zeros(frames)
    for read_a, read_b, keep_a, keep_b in plan:
        assert 0 <= read_a <= keep_a < keep_b <= read_b <= frames
        assert keep_a - read_a <= round(CONTEXT_S * sr) and read_b - keep_b <= round(CONTEXT_S * sr)
        total[keep_a:keep_b] += fade_weights(keep_a, keep_b, frames, half)
    assert plan[0][2] == 0 and plan[-1][3] == frames
    np.testing.assert_allclose(total, 1.0, atol=1e-6)


def test_demucs_short_tail_is_merged() -> None:
    from dubcore.adapters.separate.demucs import block_plan

    sr = 100
    plan = block_plan(120 * sr + 30, sr, block_s=120.0)
    assert len(plan) == 1 and plan[0][3] == 120 * sr + 30


def test_demucs_pass_fraction_tracks_segments_models_and_shifts() -> None:
    """Tiến độ trong một khối: đi theo segment_offset trên audio_length, qua từng model của bag và từng
    lần dịch (shifts); chỉ sự kiện "end" mới tính; luôn trong [0, 1] và không lùi."""
    from dubcore.adapters.separate.demucs import pass_fraction

    seg = 7 * 44_100
    length = 30 * 44_100
    assert pass_fraction({"state": "start", "audio_length": length}, 1, seg) is None
    # htdemucs (1 model), shifts 1: đoạn đầu (offset 0) xong ~ 7/30
    first = pass_fraction({"state": "end", "models": 1, "audio_length": length, "segment_offset": 0}, 1, seg)
    assert first == pytest.approx(7 / 30, abs=1e-3)
    # htdemucs_ft (bag 4 model), shifts 2: model 2, lần dịch 1, đoạn cuối -> (2 * 2 + 1 + 1) / 8
    late = pass_fraction({"state": "end", "models": 4, "model_idx_in_bag": 2, "shift_idx": 1,
                          "audio_length": length, "segment_offset": length - seg // 2}, 2, seg)
    assert late == pytest.approx(6 / 8)
    seq = []
    stride = int(seg * 0.75)
    for m in range(4):
        for s in range(2):
            for off in range(0, length + 22_050, stride):   # shifts > 0: đoạn có thể vượt audio_length
                seq.append(pass_fraction({"state": "end", "models": 4, "model_idx_in_bag": m, "shift_idx": s,
                                          "audio_length": length, "segment_offset": off}, 2, seg))
    assert all(f is not None and 0.0 <= f <= 1.0 for f in seq)
    assert seq == sorted(seq) and seq[-1] == 1.0
    # thiếu audio_length (bản demucs khác): không lỗi, chỉ thô hơn
    assert pass_fraction({"state": "end"}, 0, seg) == 1.0


# ---- faster_whisper: độ tin cậy, câu ảo giác, OOM của ctranslate2 ----

def test_segment_confidence_prefers_word_probabilities() -> None:
    from dubcore.adapters.asr.faster_whisper import segment_confidence

    words = [Word("a", 0, 1, 0.9), Word("b", 1, 2, 0.5), Word("c", 2, 3, None)]
    assert segment_confidence(words, -3.0) == pytest.approx(0.7)
    assert segment_confidence([], -0.105) == pytest.approx(0.9003, abs=1e-3)
    assert segment_confidence([], None) is None
    assert segment_confidence([], 0.5) == 1.0


def test_hallucination_rule_matches_whisper() -> None:
    from dubcore.adapters.asr.faster_whisper import is_hallucination

    assert is_hallucination(0.9, -1.5)
    assert not is_hallucination(0.9, -0.5)        # lời rõ dù no_speech cao
    assert not is_hallucination(0.2, -1.5)
    assert not is_hallucination(None, -1.5)


def _fake_whisper(monkeypatch: pytest.MonkeyPatch, language: str, n_segments: int = 3,
                  speech: list[tuple[float, float]] | None = None,
                  ) -> tuple[list[tuple[str, dict[str, Any]]], list[int], Any, Any]:
    """faster_whisper giả (venv core không có thư viện): ghi lại lệnh gọi và số câu generator đã sinh.
    speech: vùng có tiếng (giây) mà VAD giả trả về; mặc định trùng đúng các câu (không có gì để chép lại)."""
    import types
    from types import SimpleNamespace

    sr = 16_000
    fake_audio = types.ModuleType("faster_whisper.audio")
    fake_audio.decode_audio = lambda _p, sampling_rate: np.zeros(40 * sampling_rate,  # type: ignore[attr-defined]
                                                                 dtype=np.float32)
    fake_vad = types.ModuleType("faster_whisper.vad")
    spans = speech if speech is not None else [(2.0 + 5 * i, 4.0 + 5 * i) for i in range(n_segments)]
    fake_vad.VadOptions = lambda **kw: kw  # type: ignore[attr-defined]
    fake_vad.get_speech_timestamps = (  # type: ignore[attr-defined]
        lambda _a, _o, sampling_rate: [{"start": int(a * sampling_rate), "end": int(b * sampling_rate)}
                                       for a, b in spans])
    fake_pkg = types.ModuleType("faster_whisper")
    fake_pkg.audio = fake_audio  # type: ignore[attr-defined]
    fake_pkg.vad = fake_vad  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "faster_whisper", fake_pkg)
    monkeypatch.setitem(sys.modules, "faster_whisper.audio", fake_audio)
    monkeypatch.setitem(sys.modules, "faster_whisper.vad", fake_vad)
    calls: list[tuple[str, dict[str, Any]]] = []
    yielded: list[int] = []
    info = SimpleNamespace(language=language, language_probability=0.97, duration_after_vad=30.0)

    def gen() -> Any:
        for i in range(n_segments):
            yielded.append(i)
            t = 2.0 + 5 * i
            yield SimpleNamespace(text=f" Câu số {i}.", start=t, end=t + 2.0, no_speech_prob=0.01,
                                  avg_logprob=-0.2,
                                  words=[SimpleNamespace(word=" Câu", start=t, end=t + 0.5, probability=0.9),
                                         SimpleNamespace(word=f" {i}.", start=t + 0.5, end=t + 9.0,
                                                         probability=0.7)])

    def gen_piece(n: int) -> Any:
        # lát cắt chép lại: lời ở giữa lát, nhưng mốc câu mở từ đầu lát như Whisper tuần tự hay làm
        t = n / sr / 2 - 0.5
        yield SimpleNamespace(text=" Câu bị sót.", start=0.0, end=n / sr, no_speech_prob=0.01,
                              avg_logprob=-0.3,
                              words=[SimpleNamespace(word=" Câu", start=t, end=t + 0.4, probability=0.8),
                                     SimpleNamespace(word=" sót.", start=t + 0.4, end=t + 1.0,
                                                     probability=0.6)])

    class Model:
        feature_extractor = SimpleNamespace(sampling_rate=sr, chunk_length=30)

        def transcribe(self, audio: Any, **kw: Any) -> Any:
            calls.append(("tuan_tu", kw))
            if len(audio) < 40 * sr:
                return gen_piece(len(audio)), info
            return gen(), info

    class Pipeline:
        def transcribe(self, _audio: Any, **kw: Any) -> Any:
            calls.append(("theo_lo", kw))
            if kw.get("clip_timestamps"):      # lượt hai (docs/adr/1013): không nghe thấy gì thêm
                return iter([]), info
            return gen(), info

    return calls, yielded, Model(), Pipeline()


def test_faster_whisper_batched_with_vad_sequential_without(monkeypatch: pytest.MonkeyPatch,
                                                            tmp_path: Path) -> None:
    """vad_filter=true: BatchedInferencePipeline (câu theo mốc, có từ); vad_filter=false:
    WhisperModel.transcribe tuần tự (chế độ theo lô không chia được audio dài khi tắt VAD). Câu đổi sang
    Segment: từ kẹp trong câu, asr_confidence là trung bình xác suất từ."""
    calls, _yielded, model, pipeline = _fake_whisper(monkeypatch, "en")
    wav = tmp_path / "a.wav"
    wav.write_bytes(b"RIFF")
    for vad in (True, False):
        adapter: Any = registry.create("asr", "faster_whisper", {"device": "cpu", "vad_filter": vad})
        adapter._model, adapter._pipeline = model, pipeline
        seen: list[float] = []
        res = adapter.transcribe(wav, None, lambda f, _m, seen=seen: seen.append(f))
        assert res.language == "en" and res.language_prob == pytest.approx(0.97)
        assert [s.id for s in res.segments] == [1, 2, 3]
        first = res.segments[0]
        assert (first.start, first.end) == (2.0, 4.0) and [w.text for w in first.words] == ["Câu", "0."]
        assert first.words[-1].end == 4.0                       # từ kẹp trong câu
        assert first.asr_confidence == pytest.approx(0.8)
        assert seen == sorted(seen) and seen[-1] == 1.0
    (mode_vad, kw_vad), (_mode_check, kw_check), (mode_plain, kw_plain) = calls
    assert kw_check["without_timestamps"] is True and kw_check["vad_filter"] is True    # lượt kiểm, ADR 1038
    assert mode_vad == "theo_lo" and kw_vad["vad_filter"] is True and kw_vad["without_timestamps"] is False
    assert kw_vad["batch_size"] == 8 and kw_vad["beam_size"] == 5 and kw_vad["word_timestamps"] is True
    assert mode_plain == "tuan_tu" and kw_plain["vad_filter"] is False and "batch_size" not in kw_plain
    assert kw_plain["condition_on_previous_text"] is False and kw_plain["word_timestamps"] is True


def test_uncovered_spans() -> None:
    from dubcore.adapters.asr.faster_whisper import uncovered_spans

    speech = [(1.0, 5.0), (6.0, 12.0), (20.0, 20.5)]
    covered = [(1.0, 4.9), (6.2, 8.0)]
    # câu nới 0,4 s mỗi bên: (0,6; 5,3) và (5,8; 8,4) -> phần sót (8,4; 12); vùng 0,5 s ngắn quá thì bỏ
    assert uncovered_spans(speech, covered) == [(8.4, 12.0)]
    assert uncovered_spans(speech, []) == [(1.0, 5.0), (6.0, 12.0)]
    assert uncovered_spans([(0.0, 3.0)], [(0.0, 3.0)]) == []
    # hai phần sót cách nhau không quá 0,5 s thì nối
    assert uncovered_spans([(0.0, 10.0)], [(4.0, 4.1)], pad=0.1) == [(0.0, 10.0)]


def test_faster_whisper_recovers_speech_dropped_by_batched_mode(monkeypatch: pytest.MonkeyPatch,
                                                                tmp_path: Path) -> None:
    """VAD thấy lời ở 30-34 s mà chế độ theo lô không ra câu nào: chép lại riêng vùng đó tuần tự (nhiệt độ 0,
    cùng ngôn ngữ), dời mốc về cả file, thu mốc câu về từ đầu/từ cuối, đánh số lại câu theo thứ tự thời gian
    (docs/adr/0706)."""
    speech = [(2.0, 4.0), (7.0, 9.0), (12.0, 14.0), (30.0, 34.0)]
    calls, _y, model, pipeline = _fake_whisper(monkeypatch, "en", speech=speech)
    wav = tmp_path / "a.wav"
    wav.write_bytes(b"RIFF")
    adapter: Any = registry.create("asr", "faster_whisper", {"device": "cpu"})
    adapter._model, adapter._pipeline = model, pipeline
    res = adapter.transcribe(wav, None, lambda *_: None)
    assert [s.id for s in res.segments] == [1, 2, 3, 4]
    last = res.segments[-1]
    assert last.text == "Câu bị sót."
    assert last.start == pytest.approx(31.5) and last.end == pytest.approx(32.5)
    assert last.words[0].start == pytest.approx(31.5) and last.words[-1].end == pytest.approx(32.5)
    mode, kw = [c for c in calls if c[0] == "tuan_tu"][-1]
    assert mode == "tuan_tu" and kw["language"] == "en" and kw["temperature"] == 0.0
    assert kw["vad_filter"] is False and kw["condition_on_previous_text"] is False
    # Tắt VAD (giải mã tuần tự cả file) thì không có bước chép lại
    calls.clear()
    adapter = registry.create("asr", "faster_whisper", {"device": "cpu", "vad_filter": False})
    adapter._model, adapter._pipeline = model, pipeline
    assert len(adapter.transcribe(wav, None, lambda *_: None).segments) == 3 and len(calls) == 1


# ---- lượt hai nới lỏng, bộ lọc ảo giác, vùng có tiếng cho uncovered_speech (docs/adr/1013) ----

def test_pad_spans_and_relaxed_windows() -> None:
    from dubcore.adapters.asr.faster_whisper import pack_windows, pad_spans, relaxed_windows

    assert pad_spans([(1.0, 2.0), (2.5, 3.0), (10.0, 10.2)], 0.4, duration=10.5) == [(0.6, 3.4), (9.6, 10.5)]
    assert pad_spans([(0.1, 0.5)], 0.4) == [(0.0, 0.9)]
    # ngữ cảnh tối đa 1 s mỗi bên, không quá nửa khoảng trống tới phần sót kề: hai lát không chồng nhau
    wins = relaxed_windows([(5.0, 5.5), (6.5, 7.0), (20.0, 21.0)], 30.0)
    assert wins == [(4.0, 6.0, 5.0, 5.5), (6.0, 8.0, 6.5, 7.0), (19.0, 22.0, 20.0, 21.0)]
    assert all(a[1] <= b[0] for a, b in zip(wins, wins[1:]))
    # phần sót dài hơn lát tối đa (28 s - 2 s ngữ cảnh) được chia đều; kẹp trong [0, duration]
    long = relaxed_windows([(0.5, 60.5)], 61.0)
    assert len(long) == 3 and long[0][0] == 0.0 and long[-1][1] == 61.0
    assert all(b - a <= 28.0 + 1e-9 for a, b, _lo, _hi in long)
    assert [(lo, hi) for _a, _b, lo, hi in long] == [(0.5, 20.5), (20.5, 40.5), (40.5, 60.5)]
    # gói lát vào cửa sổ: tổng độ dài + 0,6 s lặng giữa hai lát không quá 28 s, giữ thứ tự
    wins3 = [(0.0, 10.0, 1.0, 9.0), (20.0, 28.0, 21.0, 27.0), (30.0, 38.0, 31.0, 37.0),
             (40.0, 68.0, 41.0, 67.0), (70.0, 71.0, 70.2, 70.8)]
    assert pack_windows(wins3) == [[0, 1, 2], [3], [4]]
    assert pack_windows([]) == []


def test_recovery_problem_flags_hallucinations_only() -> None:
    from dubcore.adapters.asr.faster_whisper import compression_ratio, normalize_text, recovery_problem

    assert normalize_text("  What's THAT?! ") == "whatsthat" and normalize_text("你好，世界。") == "你好世界"
    assert compression_ratio("") == 0.0
    loop = "I'm going home now. " * 8
    assert compression_ratio(loop) > 2.4 and recovery_problem(loop) == "lời lặp vòng"
    assert recovery_problem("我们走吧" * 12) == "lời lặp vòng"
    # tiếng cười dài nén được nhiều nhưng chỉ một từ: giữ để khâu dịch nhận là câu không lời
    assert recovery_problem("Ha ha ha ha ha ha ha ha ha ha ha ha ha ha ha ha ha ha ha ha.") is None
    assert recovery_problem("哈哈哈哈哈哈哈哈哈哈哈哈哈哈哈哈哈哈哈哈") is None
    for text in ("Thanks for watching!", "Thank you for watching.", "Subtitles by the Amara.org community",
                 "请不吝点赞 订阅 转发 打赏支持明镜与点点栏目", "谢谢观看", "中文字幕志愿者 杨洁"):
        assert recovery_problem(text) == "câu ảo giác quen thuộc", text
    neighbors = ["Something's wrong. We're gonna find out what's happening.", "No, no, no!"]
    assert recovery_problem("something's wrong", neighbors) == "lặp câu kề"
    assert recovery_problem("No, no, no!", neighbors) == "lặp câu kề"
    assert recovery_problem("No.", neighbors) is None            # ngắn: lặp từ của câu kề là chuyện thường
    assert recovery_problem("Get out of here!", neighbors) is None
    assert recovery_problem("...") == "không có chữ"


def _fake_relaxed(monkeypatch: pytest.MonkeyPatch, speech: list[tuple[float, float]],
                  pieces: dict[float, list[tuple[str, float, float, float]]],
                  main: list[tuple[str, float, float, list[tuple[str, float, float, float]]]] | None = None,
                  ) -> tuple[list[tuple[str, dict[str, Any]]], Any, Any]:
    """faster_whisper giả cho lượt hai: lượt theo lô ra hai câu (2-4 s, 7-9 s); lượt một (tuần tự) chỉ ra câu
    không lời (bị lọc); lượt hai (theo lô, clip_timestamps trên mảng ghép các lát) trả mỗi cửa sổ một câu. Mẫu
    audio là chính mốc thời gian của nó (giây), nên trong mảng ghép vẫn biết mỗi mẫu đến từ đâu: từ của pieces
    ([(từ, đầu, cuối, xác suất)] mốc cả file, khoá là đầu phần sót) được đổi sang mốc trong mảng ghép."""
    import types
    from types import SimpleNamespace

    sr = 16_000
    fake_audio = types.ModuleType("faster_whisper.audio")
    fake_audio.decode_audio = (  # type: ignore[attr-defined]
        lambda _p, sampling_rate: np.arange(40 * sampling_rate, dtype=np.float64) / sampling_rate)
    fake_vad = types.ModuleType("faster_whisper.vad")
    fake_vad.VadOptions = lambda **kw: kw  # type: ignore[attr-defined]
    fake_vad.get_speech_timestamps = (  # type: ignore[attr-defined]
        lambda _a, opts, sampling_rate: [{"start": int(a * sampling_rate), "end": int(b * sampling_rate)}
                                         for a, b in speech])
    fake_pkg = types.ModuleType("faster_whisper")
    monkeypatch.setitem(sys.modules, "faster_whisper", fake_pkg)
    monkeypatch.setitem(sys.modules, "faster_whisper.audio", fake_audio)
    monkeypatch.setitem(sys.modules, "faster_whisper.vad", fake_vad)
    calls: list[tuple[str, dict[str, Any]]] = []
    info = SimpleNamespace(language="en", language_probability=0.97, duration_after_vad=30.0)

    def raw(text: str, start: float, end: float, words: list[tuple[str, float, float, float]],
            nsp: float = 0.01, lp: float = -0.2) -> Any:
        return SimpleNamespace(text=text, start=start, end=end, no_speech_prob=nsp, avg_logprob=lp,
                               words=[SimpleNamespace(word=w, start=a, end=b, probability=p)
                                      for w, a, b, p in words])

    class Model:
        feature_extractor = SimpleNamespace(sampling_rate=sr, chunk_length=30)

        def transcribe(self, audio: Any, **kw: Any) -> Any:
            calls.append(("tuan_tu", kw))
            n = len(audio) / sr
            return iter([raw(" Hmm.", 0.0, n, [(" Hmm.", 0.0, n, 0.1)], nsp=0.9, lp=-1.5)]), info

    class Pipeline:
        last_speech_timestamp = 99.0

        def transcribe(self, _audio: Any, **kw: Any) -> Any:
            calls.append(("theo_lo", kw))
            clips = kw.get("clip_timestamps")
            if not clips:
                if main is not None:
                    return iter([raw(t, a, b, ws) for t, a, b, ws in main]), info
                return iter([raw(" First line.", 2.0, 4.0, [(" First", 2.0, 2.5, 0.9),
                                                            (" line.", 2.5, 4.0, 0.9)]),
                             raw(" Second line.", 7.0, 9.0, [(" Second", 7.0, 7.5, 0.9),
                                                             (" line.", 7.5, 9.0, 0.9)])]), info
            assert self.last_speech_timestamp == 0.0
            out = []
            for clip in clips:
                part = _audio[int(round(clip["start"] * sr)):int(round(clip["end"] * sr))]
                words = []
                for key, items in pieces.items():
                    if not np.any(np.abs(part - key) < 1.0 / sr):
                        continue
                    for w, a, b, p in items:   # mốc cả file -> mốc trong mảng ghép
                        at = [clip["start"] + float(np.argmin(np.abs(part - t))) / sr for t in (a, b)]
                        words.append((w, at[0], at[1], p))
                words.sort(key=lambda w: w[1])
                out.append(raw("".join(w[0] for w in words), clip["start"], clip["end"], words))
            return iter(out), info

    return calls, Model(), Pipeline()


def test_faster_whisper_relaxed_pass_recovers_short_lines_and_rejects_hallucinations(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Lượt một chỉ ra câu không lời nên mọi phần sót còn nguyên; lượt hai chép lại theo lô một lần, mỗi phần
    sót một lát có ngữ cảnh, các lát ghép chung một cửa sổ: giữ "No!" đúng mốc cả file (bỏ từ "line." của câu
    kề lọt vào lát), bỏ câu ảo giác quen thuộc, câu xác suất thấp và câu lặp câu kề. Kết quả có speech là vùng
    có tiếng không đệm."""
    speech = [(2.0, 4.0), (4.6, 5.2), (7.0, 9.0), (9.6, 10.4), (15.0, 16.0), (20.0, 21.0)]
    pieces = {
        4.6: [(" line.", 3.5, 3.95, 0.9), (" No!", 4.65, 5.1, 0.92)],
        15.0: [(" Thanks", 15.0, 15.3, 0.9), (" for", 15.3, 15.5, 0.9), (" watching!", 15.5, 16.0, 0.9)],
        20.0: [(" mumble", 20.1, 20.9, 0.2)],
        9.6: [(" Second", 9.6, 9.9, 0.8), (" line.", 9.9, 10.4, 0.8)],
    }
    calls, model, pipeline = _fake_relaxed(monkeypatch, speech, pieces)
    wav = tmp_path / "a.wav"
    wav.write_bytes(b"RIFF")
    adapter: Any = registry.create("asr", "faster_whisper", {"device": "cpu"})
    adapter._model, adapter._pipeline = model, pipeline
    res = adapter.transcribe(wav, "en", lambda *_: None)
    assert [(s.id, s.text) for s in res.segments] == [(1, "First line."), (2, "No!"), (3, "Second line.")]
    no = res.segments[1]
    assert (no.start, no.end) == (pytest.approx(4.65, abs=1e-3), pytest.approx(5.1, abs=1e-3))
    assert [w.text for w in no.words] == ["No!"]
    assert no.asr_confidence == pytest.approx(0.92)
    assert res.speech == speech
    modes = [m for m, _kw in calls]
    assert modes[0] == "theo_lo" and modes[-1] == "theo_lo" and modes.count("theo_lo") == 3   # chính, kiểm, lượt hai
    assert modes.count("tuan_tu") == 4          # lượt một: mỗi phần sót (đã đệm 0,4 s) một lần
    kw = calls[-1][1]
    assert kw["vad_filter"] is False and kw["without_timestamps"] is True and kw["word_timestamps"] is True
    assert kw["language"] == "en" and kw["beam_size"] == 5
    # bốn lát (3,6-6,2; 8,6-11,4; 14-17; 19-22) ghép vào một cửa sổ, lặng 0,6 s giữa hai lát
    packed = 2.6 + 2.8 + 3 + 3 + 3 * 0.6
    assert kw["clip_timestamps"] == [{"start": 0.0, "end": pytest.approx(packed, abs=1e-3)}]
    # tắt lượt hai: không có lệnh theo lô thứ hai, câu "No!" vẫn sót
    calls.clear()
    adapter = registry.create("asr", "faster_whisper", {"device": "cpu", "recover_relaxed": False})
    adapter._model, adapter._pipeline = model, pipeline
    res = adapter.transcribe(wav, "en", lambda *_: None)
    assert [s.text for s in res.segments] == ["First line.", "Second line."] and res.speech == speech
    assert [m for m, _kw in calls].count("theo_lo") == 2


# ---- lấp lỗ sau căn mốc: transcribe_gaps và bộ lọc tiếng vọng (docs/adr/1021) ----

def test_echo_problem_rejects_echo_of_adjacent_words() -> None:
    from dubcore.adapters.asr.faster_whisper import echo_problem
    from dubcore.core.interfaces import Segment, Word

    prev = Segment(id=1, start=40.0, end=42.7, text="我就恨",
                   words=[Word("我", 42.1, 42.4), Word("就", 42.4, 42.65), Word("恨", 42.65, 42.67)])
    nxt = Segment(id=2, start=47.6, end=49.0, text="端妃那碗",
                  words=[Word("端", 47.6, 47.8), Word("妃", 47.8, 48.0), Word("那", 48.0, 48.1)])

    def seg(text: str, a: float, b: float) -> Segment:
        return Segment(id=0, start=a, end=b, text=text, words=[Word(text, a, b)])

    assert echo_problem(seg("恨", 43.2, 43.6), [prev, nxt]) == "lặp từ ngay trước"     # phần ngân của "恨"
    assert echo_problem(seg("就恨", 42.9, 43.2), [prev, nxt]) == "lặp từ ngay trước"
    assert echo_problem(seg("端", 47.2, 47.5), [prev, nxt]) == "lặp từ ngay sau"       # mốc "端" lệch
    assert echo_problem(seg("路", 43.0, 43.3), [prev, nxt]) is None                    # chữ mới thật
    assert echo_problem(seg("当然不会再有孩子了", 43.0, 45.0), [prev, nxt]) is None
    # từ 60 % chữ đã có trong lời câu sẵn có trong vòng 2,5 s: mốc căn lệch ("岂" trước "岂不闻")
    assert echo_problem(seg("恨", 44.0, 44.4), [prev, nxt]) == "lời đã có ở câu kề"
    assert echo_problem(seg("好", 44.0, 44.4), [prev, nxt]) is None
    assert echo_problem(seg("恨", 46.0, 46.4), [prev, nxt]) is None                    # xa quá 2,5 s
    assert echo_problem(seg("妃那碗", 49.5, 50.5), [prev, nxt]) == "lời đã có ở câu kề"
    assert echo_problem(seg("护住我用", 45.0, 46.0), [prev, nxt]) is None              # 0/4 chữ đã có
    eng = Segment(id=3, start=60.0, end=61.0, text="No, stop.", words=[Word("No,", 60.0, 60.3),
                                                                      Word("stop.", 60.3, 61.0)])
    assert echo_problem(seg("No", 62.5, 62.8), [eng]) == "lời đã có ở câu kề"
    assert echo_problem(Segment(0, 62.5, 63.4, "No way", [Word("No", 62.5, 62.8), Word("way", 62.8, 63.4)]),
                        [eng]) is None                                                  # 1/2 từ: giữ


def test_echo_problem_drops_fragments_stuck_to_existing_words() -> None:
    """Mảnh tới hai chữ Hán (hoặc một từ) dính vào từ sẵn có (dưới 0,3 s): chữ đầu/cuối câu bị căn mốc đẩy
    ra, chèn vào thì chia lại câu ra "我给他丞准备的好酒"; mảnh đứng riêng ("兄长" giữa hai quãng lặng) thì
    giữ."""
    from dubcore.adapters.asr.faster_whisper import echo_problem
    from dubcore.core.interfaces import Segment, Word

    line = Segment(id=1, start=40.7, end=41.8, text="我给他准备的好酒",
                   words=[Word("我", 40.7, 40.9), Word("给", 40.9, 41.0), Word("他", 41.0, 41.1),
                          Word("准备", 41.1, 41.4), Word("的好酒", 41.4, 41.8)])

    def seg(text: str, a: float, b: float) -> Segment:
        return Segment(id=0, start=a, end=b, text=text, words=[Word(text, a, b)])

    assert echo_problem(seg("丞", 41.12, 41.3), [line]) == "mảnh dính vào câu kề"
    assert echo_problem(seg("兄长", 45.0, 45.6), [line]) is None
    assert echo_problem(seg("丞相来了", 42.0, 43.0), [line]) is None          # bốn chữ: không phải mảnh
    eng = Segment(id=2, start=10.0, end=11.0, text="Get out", words=[Word("Get", 10.0, 10.4),
                                                                     Word("out", 10.4, 11.0)])
    assert echo_problem(seg("now", 11.1, 11.4), [eng]) == "mảnh dính vào câu kề"
    assert echo_problem(seg("Stop", 13.0, 13.4), [eng]) is None


def test_hallucinated_words_across_slices() -> None:
    """Câu ảo giác quen thuộc trải qua nhiều lát của một cửa sổ: tìm trên lời cả cửa sổ, bỏ đúng các từ của
    nó."""
    from dubcore.adapters.asr.faster_whisper import hallucinated_words

    words = [" 兄", "长", " 优优", "独播", "剧", "场", " Yo", " Television", " Series", " Exclusive", " 快"]
    assert hallucinated_words(words) == {3, 4, 5, 7, 8, 9}
    assert hallucinated_words([" I", " watched", " television", " all", " day."]) == set()
    assert hallucinated_words([]) == set()


def test_faster_whisper_transcribe_gaps(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Lỗ do run_asr đưa vào (trong lòng một câu): chép một lần theo lô như lượt hai, giữ từ trong lỗ, mốc cả
    file; bỏ tiếng vọng của từ ngay trước và câu xác suất thấp (docs/adr/1021)."""
    from dubcore.core.interfaces import Segment, Word

    pieces = {5.0: [(" Hidden", 5.0, 5.4, 0.9), (" line", 5.4, 6.0, 0.9)],
              9.2: [(" line.", 9.25, 9.55, 0.8)],
              12.0: [(" mumble", 12.1, 12.6, 0.2)]}
    calls, model, pipeline = _fake_relaxed(monkeypatch, [], pieces)
    wav = tmp_path / "a.wav"
    wav.write_bytes(b"RIFF")
    seg = Segment(id=1, start=2.0, end=9.0, text="First line.",
                  words=[Word("First", 2.0, 2.5, 0.9), Word("line.", 8.5, 9.0, 0.9)])
    adapter: Any = registry.create("asr", "faster_whisper", {"device": "cpu"})
    assert adapter.fill_gaps is True
    with pytest.raises(AdapterError):
        adapter.transcribe_gaps(wav, [(5.0, 6.0)], "en", [seg])            # chưa load
    adapter._model, adapter._pipeline = model, pipeline
    assert adapter.transcribe_gaps(wav, [], "en", [seg]) == [] and calls == []
    found = adapter.transcribe_gaps(wav, [(9.2, 9.6), (5.0, 6.0), (12.0, 12.7)], "en", [seg])
    assert [(s.text, round(s.start, 2), round(s.end, 2)) for s in found] == [("Hidden line", 5.0, 6.0)]
    assert [w.text for w in found[0].words] == ["Hidden", "line"]
    (mode, kw), = calls
    assert mode == "theo_lo" and kw["clip_timestamps"] and kw["without_timestamps"] is True
    assert kw["language"] == "en" and kw["vad_filter"] is False


def test_parse_cpu_list() -> None:
    from dubcore.adapters.asr.faster_whisper import parse_cpu_list

    assert parse_cpu_list("0-7\n") == set(range(8))
    assert parse_cpu_list("0-3,8,10-11") == {0, 1, 2, 3, 8, 10, 11}
    assert parse_cpu_list("") == set()


def test_pin_to_performance_cores(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """CPU lai: mọi luồng của tiến trình chỉ còn chạy trên P-core được phép (docs/adr/0707); không phải CPU
    lai, cpuset không có P-core hoặc đã chỉ chạy trên P-core thì không đổi gì."""
    from dubcore.adapters.asr import faster_whisper as fw

    calls: list[tuple[int, set[int]]] = []
    allowed = {0, 1, 2, 3, 8, 9, 10, 11}
    monkeypatch.setattr(fw.os, "sched_getaffinity", lambda _pid: set(allowed))
    monkeypatch.setattr(fw.os, "sched_setaffinity", lambda pid, cpus: calls.append((pid, set(cpus))))
    monkeypatch.setattr(fw.os, "listdir", lambda _p: ["100", "101"])
    cpulist = tmp_path / "cpus"
    assert fw.pin_to_performance_cores(cpulist) is None and calls == []          # không phải CPU lai
    cpulist.write_text("0-7\n")
    assert fw.pin_to_performance_cores(cpulist) == {0, 1, 2, 3}
    assert calls == [(100, {0, 1, 2, 3}), (101, {0, 1, 2, 3})]
    calls.clear()
    allowed = {0, 1}
    assert fw.pin_to_performance_cores(cpulist) is None and calls == []          # đã chỉ chạy trên P-core
    allowed = {8, 9}
    assert fw.pin_to_performance_cores(cpulist) is None and calls == []          # cpuset không có P-core
    cpulist.write_text("không phải danh sách CPU")
    allowed = {0, 8}
    assert fw.pin_to_performance_cores(cpulist) is None and calls == []


def test_faster_whisper_pins_only_int8_on_cpu(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Ghim P-core chỉ khi int8 chạy CPU; float32 trên CPU (tái lập được ở mọi loại nhân) thì không ghim."""
    import types

    from dubcore.adapters.asr import faster_whisper as fw

    pinned: list[int] = []
    monkeypatch.setattr(fw, "pin_to_performance_cores", lambda: pinned.append(1) or None)
    fake = types.ModuleType("faster_whisper")
    fake.WhisperModel = lambda *a, **k: object()  # type: ignore[attr-defined]
    fake.BatchedInferencePipeline = lambda model: model  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "faster_whisper", fake)
    model = tmp_path / "m"
    model.mkdir()
    for name in ("model.bin", "config.json"):
        (model / name).write_text("x")
    for compute_type, expect in (("int8", 1), ("float32", 0)):
        pinned.clear()
        adapter: Any = registry.create("asr", "faster_whisper", {"model": str(model), "device": "cpu",
                                                                 "compute_type": compute_type})
        adapter.load()
        assert len(pinned) == expect, compute_type


def test_faster_whisper_stops_early_on_unsupported_language(monkeypatch: pytest.MonkeyPatch,
                                                            tmp_path: Path) -> None:
    """Nhận ra ngôn ngữ ngoài en/zh: lấy một câu làm bằng chứng có lời rồi dừng, không chép hết phim; run_asr
    báo LANGUAGE_NOT_SUPPORTED kèm detected_lang."""
    _calls, yielded, model, pipeline = _fake_whisper(monkeypatch, "ja", n_segments=5)
    wav = tmp_path / "a.wav"
    wav.write_bytes(b"RIFF")
    adapter: Any = registry.create("asr", "faster_whisper", {"device": "cpu"})
    adapter._model, adapter._pipeline = model, pipeline
    res = adapter.transcribe(wav, None, lambda *_: None)
    assert res.language == "ja" and len(res.segments) == 1 and yielded == [0]


def test_ct2_oom_detection() -> None:
    from dubcore.adapters.asr.faster_whisper import is_ct2_oom

    assert is_ct2_oom(RuntimeError("CUDA failed with error out of memory"))
    assert is_ct2_oom(RuntimeError("cuBLAS failed with status CUBLAS_STATUS_ALLOC_FAILED"))
    assert not is_ct2_oom(RuntimeError("Unable to open file 'model.bin'"))
    assert not is_ct2_oom(ValueError("out of memory"))


def test_faster_whisper_rejects_foreign_language_before_load_check(tmp_path: Path) -> None:
    adapter: Any = registry.create("asr", "faster_whisper", {"device": "cpu"})
    adapter._pipeline = object()                  # coi như đã nạp: kiểm ngôn ngữ đứng trước mọi việc khác
    with pytest.raises(AdapterError) as ei:
        adapter.transcribe(tmp_path / "a.wav", "fr", lambda *_: None)
    assert ei.value.code == "LANGUAGE_NOT_SUPPORTED" and ei.value.details["detected_lang"] == "fr"


# ---- whisperx_align: mốc từ, gom chữ Hán ----

def test_fill_times_interpolates_and_clamps() -> None:
    from dubcore.adapters.asr.whisperx_align import fill_times

    raw = [{"word": "Hello,", "start": 0.9, "end": 1.4, "score": 0.8}, {"word": "1990"},
           {"word": "world", "start": 1.6, "end": 9.0}, {"word": "  "}]
    words = fill_times(raw, 1.0, 2.0)
    assert [w.text for w in words] == ["Hello,", "1990", "world"]
    assert (words[0].start, words[0].end) == (1.0, 1.4)
    assert (words[1].start, words[1].end) == (1.4, 1.4)      # không căn được: lấy mốc từ liền trước
    assert (words[2].start, words[2].end) == (1.6, 2.0)      # kẹp trong câu
    assert words[0].score == 0.8 and words[1].score is None


def _chars(text: str) -> list[Word]:
    return [Word(ch, i * 0.1, i * 0.1 + 0.1, 0.5) for i, ch in enumerate(c for c in text if not c.isspace())]


def test_group_cjk_words_with_cutter() -> None:
    from dubcore.adapters.asr.whisperx_align import group_cjk_words

    text = "福克兰群岛的官方货币，2020年iPhone。"
    cut = ["福克兰", "群岛", "的", "官方", "货币", "，", "2020", "年", "iPhone", "。"]
    words = group_cjk_words(_chars(text), text, lambda _t: cut)
    assert [w.text for w in words] == ["福克兰", "群岛", "的", "官方", "货币", "2020", "年", "iPhone"]
    assert words[0].start == pytest.approx(0.0) and words[0].end == pytest.approx(0.3)
    assert words[-1].end == pytest.approx(2.2)     # iPhone: ký tự 16..21


def test_group_cjk_words_without_jieba_and_mismatch() -> None:
    from dubcore.adapters.asr.whisperx_align import group_cjk_words

    text = "我们 2020 年"
    words = group_cjk_words(_chars(text), text, None)
    assert [w.text for w in words] == ["我", "们", "2020", "年"]
    # bộ tách từ lệch với ký tự đã căn: phần còn lại giữ theo ký tự, không mất chữ nào
    odd = group_cjk_words(_chars("我们走"), "我们走", lambda _t: ["我们", "跑"])
    assert [w.text for w in odd] == ["我们", "走"]


def test_align_windows_pad_without_crossing_neighbours() -> None:
    """Cửa sổ căn mốc nới tối đa 1 s mỗi bên, không quá nửa khoảng trống tới câu kề, không đệm phía câu đang
    chồng câu khác, kẹp trong [0, độ dài audio]; thứ tự vào không ảnh hưởng."""
    from dubcore.adapters.asr.whisperx_align import align_windows
    from dubcore.core.interfaces import Segment

    segs = [Segment(1, 1.0, 4.0, "a"), Segment(2, 4.6, 8.0, "b"), Segment(3, 12.0, 15.0, "c"),
            Segment(4, 14.5, 16.0, "d")]
    want = [(0.0, 4.3), (4.3, 9.0), (11.0, 15.0), (14.5, 15.8)]
    got = align_windows(segs, 15.8)
    assert [pytest.approx(w) for w in want] == got
    rev = align_windows(list(reversed(segs)), 15.8)
    assert [pytest.approx(w) for w in reversed(want)] == rev
    assert align_windows([Segment(1, 0.3, 2.0, "x")], 2.4) == [(0.0, 2.4)]
    assert align_windows([], 10.0) == []


def _fake_aligner(monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
                  words_for: Any) -> tuple[Any, Path, list[tuple[float, float]]]:
    """Adapter whisperx_align với module alignment giả: words_for(văn bản, cửa sổ) -> words kiểu WhisperX."""
    from types import SimpleNamespace

    import soundfile as sf

    wav = tmp_path / "a16.wav"
    sf.write(str(wav), np.zeros(16_000 * 20, dtype=np.float32), 16_000)
    windows: list[tuple[float, float]] = []

    def align(transcript: Any, _model: Any, _meta: Any, _audio: Any, _device: str, **_kw: Any) -> Any:
        tr = transcript[0]
        windows.append((tr["start"], tr["end"]))
        return {"segments": [{"start": tr["start"], "end": tr["end"], "text": tr["text"],
                              "words": words_for(tr["text"], (tr["start"], tr["end"]))}]}

    adapter: Any = registry.create("align", "whisperx_align", {"device": "cpu"})
    adapter._ready = True
    adapter._alignment = SimpleNamespace(nltk_load=None, align=align)
    adapter._model, adapter._meta, adapter._lang, adapter._cut = object(), {"language": "en"}, "en", None
    return adapter, wav, windows


def test_align_only_expands_segment_to_aligned_words(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Whisper trễ đầu câu và sớm cuối câu: câu được nới cho chứa trọn các từ căn trong cửa sổ đã nới; từ căn
    nằm gọn trong câu thì mốc câu giữ nguyên (không thu hẹp); câu không căn được giữ mốc và words của
    Whisper."""
    from dubcore.core.interfaces import Segment

    aligned = {
        "Aerosmith have cancelled": [{"word": "Aerosmith", "start": 5.9, "end": 6.6, "score": 0.9},
                                     {"word": "have", "start": 6.7, "end": 6.9, "score": 0.8},
                                     {"word": "cancelled", "start": 7.0, "end": 9.8, "score": 0.9}],
        "The scenes": [{"word": "The", "start": 10.9, "end": 11.0, "score": 0.9},
                       {"word": "scenes", "start": 11.1, "end": 11.6, "score": 0.9}],
        "Không căn được": [],
    }
    adapter, wav, windows = _fake_aligner(monkeypatch, tmp_path, lambda text, _w: aligned[text])
    whisper_words = [Word("Không", 15.2, 15.6, 0.5), Word("căn", 15.6, 16.0, 0.5),
                     Word("được", 16.0, 16.4, 0.5)]
    segs = [Segment(2, 6.48, 9.16, "Aerosmith have cancelled"), Segment(3, 10.7, 12.0, "The scenes"),
            Segment(4, 15.2, 16.4, "Không căn được", words=whisper_words)]
    out = adapter.align(wav, segs, "en", lambda *_: None)
    assert [s.id for s in out] == [2, 3, 4]
    assert (out[0].start, out[0].end) == (5.9, 9.8)                  # nới cả hai đầu theo từ đã căn
    assert (out[1].start, out[1].end) == (10.7, 12.0)                # từ nằm trong câu: không thu hẹp
    assert (out[2].start, out[2].end) == (15.2, 16.4) and out[2].words == whisper_words
    for seg in out:
        assert all(seg.start <= w.start <= w.end <= seg.end for w in seg.words)
    # cửa sổ: câu đầu nới 1 s bên trái (không có câu trước), phải nới nửa khoảng trống 9,16 -> 10,7
    assert windows[0] == pytest.approx((5.48, 9.93)) and windows[1] == pytest.approx((9.93, 13.0))
    assert out[0].end <= out[1].start


def test_whole_text_splitter_keeps_one_sentence() -> None:
    from types import SimpleNamespace

    from dubcore.adapters.asr.whisperx_align import _no_sentence_split

    original = object()
    mod = SimpleNamespace(nltk_load=original)
    with _no_sentence_split(mod):
        splitter = mod.nltk_load("tokenizers/punkt_tab/english.pickle")
        assert splitter.span_tokenize("One. Two. Three.") == [(0, 16)]
    assert mod.nltk_load is original


# ---- pyannote: lượt nói ----

def test_merge_turns_joins_same_speaker() -> None:
    from dubcore.adapters.diarize.pyannote import merge_turns

    turns = [SpeakerTurn(2.0, 3.0, "B"), SpeakerTurn(0.0, 1.0, "A"), SpeakerTurn(1.0, 1.5, "A")]
    assert merge_turns(turns) == [SpeakerTurn(0.0, 1.5, "A"), SpeakerTurn(2.0, 3.0, "B")]


def test_make_exclusive_removes_overlap() -> None:
    from dubcore.adapters.diarize.pyannote import make_exclusive

    turns = [SpeakerTurn(0.0, 5.0, "A"), SpeakerTurn(2.0, 3.0, "B"), SpeakerTurn(4.5, 6.0, "C")]
    out = make_exclusive(turns)
    assert out == [SpeakerTurn(0.0, 2.0, "A"), SpeakerTurn(2.0, 3.0, "B"), SpeakerTurn(3.0, 4.5, "A"),
                   SpeakerTurn(4.5, 6.0, "C")]
    for a, b in zip(out, out[1:]):
        assert b.start >= a.end


def test_speaker_bounds() -> None:
    from dubcore.adapters.diarize.pyannote import _bounds

    assert _bounds(None, None) == (None, None)
    assert _bounds(0, 3) == (None, 3)
    assert _bounds(4, 2) == (2, 2)
    assert _bounds(2, None) == (2, None)
