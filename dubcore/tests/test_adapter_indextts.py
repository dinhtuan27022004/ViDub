"""Adapter IndexTTS (tts.indextts2_vi, tts.indextts25_base, tts.indextts25_vi).

Phần không cần model chạy ở mọi venv: đăng ký, capabilities theo khối YAML, front-end văn bản, chia token ép
dừng, cắt lặng, mã lỗi, đường synthesize với model giả. Phần cần torch + transformers (venv indextts):
LogitsProcessor ép dừng và các hàm bọc gắn vào GPT/S2M chạy trên model giả nhỏ. Phần @pytest.mark.model nạp
checkpoint thật (GPU nếu còn đủ VRAM, không thì bỏ qua) và kiểm núm thời lượng.
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections import deque
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
import soundfile as sf

from dubcore.adapters.tts import indextts as it
from dubcore.core import registry
from dubcore.core.audio_utils import speech_span
from dubcore.core.config import load_config
from dubcore.core.interfaces import AdapterError, TTSAdapter, TTSRequest, VoiceRef
from dubcore.core.interfaces import DurationControl as DC

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "configs" / "pipeline.yaml"
MEDIA = Path(__file__).resolve().parent / "fixtures" / "media"
NAMES = ("indextts2_vi", "indextts25_base", "indextts25_vi")


@pytest.fixture(scope="module")
def cfg() -> dict[str, Any]:
    return load_config(CONFIG)


def _block(cfg: dict[str, Any], name: str, oom: int = 0) -> dict[str, Any]:
    """Khối cấu hình của adapter: indextts25_vi là khối gốc stages.tts (ADR 0992), hai bản kia là preset."""
    preset = None if name == cfg["stages"]["tts"]["adapter"] else name
    return registry.resolve_stage(cfg, "tts", "gpu12", oom, preset, None)


# ---- đăng ký, capabilities ----

def test_import_is_light() -> None:
    code = ("import sys; import dubcore.adapters.tts.indextts as m; "
            "assert 'torch' not in sys.modules and 'indextts' not in sys.modules, sorted(sys.modules)")
    subprocess.run([sys.executable, "-c", code], check=True, cwd=ROOT)


@pytest.mark.parametrize("name", NAMES)
def test_registered_and_created_from_yaml(cfg: dict[str, Any], name: str) -> None:
    spec = registry.get_spec("tts", name)
    assert spec.venv == "indextts" and spec.venv in cfg["envs"]
    for oom in (0, 1):
        st = _block(cfg, name, oom)
        assert st["adapter"] == name
        adapter = registry.create_from_config("tts", st)
        assert isinstance(adapter, TTSAdapter)
        assert type(adapter).name == name and adapter._tts is None   # chưa nạp gì
        if oom:
            assert adapter.max_text_tokens_per_segment == 60
    caps = registry.create_from_config("tts", _block(cfg, name)).capabilities
    assert caps.languages == frozenset({"vi"}) and caps.sample_rate == it.SAMPLE_RATE
    assert caps.clone and caps.clone_per_line and not caps.needs_ref_text
    assert caps.needs_gpu and caps.vram_gb > 0 and caps.license
    assert DC.TOKENS in caps.duration_controls and DC.NONE in caps.duration_controls
    assert caps.duration_embedding is False                       # checkpoint chính chưa có mức 3
    assert caps.max_ref_seconds == 15.0 and caps.seed_deterministic
    assert caps.emotion_ref                                       # emo_audio_prompt (docs/adr/1020)
    assert caps.vram_measured is True                             # số đo NVML thật (docs/adr/0733)


def test_vram_measured_only_for_measured_precision() -> None:
    assert it.IndexTTS2Vi("/x").capabilities.vram_gb == 6.5
    assert it.IndexTTS25Vi("/x").capabilities.vram_gb == 8.0
    assert it.IndexTTS2Vi("/x", use_fp16=False).capabilities.vram_measured is False
    assert it.IndexTTS25Vi("/x", use_bf16=True).capabilities.vram_measured is False
    assert it.IndexTTS25Vi("/x", vram_gb=12.0).capabilities.vram_measured is False
    assert it.IndexTTS25Vi("/x", device="cpu").capabilities.vram_measured is False


def test_speed_capability_per_version(cfg: dict[str, Any]) -> None:
    v2 = registry.create_from_config("tts", _block(cfg, "indextts2_vi")).capabilities
    assert DC.SPEED not in v2.duration_controls and v2.speed_range is None   # bản 2.0 không có núm tốc độ
    patched = it.IndexTTS2Vi("/khong-co", patch_duration_factor=True).capabilities
    assert DC.SPEED in patched.duration_controls and patched.speed_range == (0.5, 2.0)
    for name in ("indextts25_base", "indextts25_vi"):
        caps = registry.create_from_config("tts", _block(cfg, name)).capabilities
        assert DC.SPEED in caps.duration_controls and caps.speed_range == (0.5, 2.0)
    no_stop = it.IndexTTS25Vi("/khong-co", forced_stop=False).capabilities
    assert no_stop.duration_controls == frozenset({DC.NONE, DC.SPEED})
    cpu = it.IndexTTS25Vi("/khong-co", device="cpu").capabilities
    assert cpu.needs_gpu is False and cpu.vram_gb == 0.0


def test_presets_carry_measured_speaking_pace(cfg: dict[str, Any]) -> None:
    """Mức 2 đặt T theo ước lượng độ dài tự nhiên của DurationController: preset 2.5 khai tốc độ nói đo được
    để câu vừa khe không bị nén (docs/adr/0733); oom_fallback giữ nguyên khối duration."""
    from dubcore.tts.duration import policy_from_options

    for name, sps in (("indextts25_vi", 0.24), ("indextts25_base", 0.17), ("indextts2_vi", 0.27)):
        for oom in (0, 1):
            policy = policy_from_options(_block(cfg, name, oom), {})
            assert policy.sec_per_syllable == sps and policy.max_total_speedup == 1.3


def test_duration_embedding_declared_only_with_tokens() -> None:
    assert it.IndexTTS25Vi("/khong-co", duration_embedding=True).capabilities.duration_embedding is True
    with pytest.raises(AdapterError) as ei:
        it.IndexTTS25Vi("/khong-co", duration_embedding=True, forced_stop=False)
    assert ei.value.code == "INVALID_ADAPTER_PARAMS"


@pytest.mark.parametrize("params", [{"bad_key": 1}, {"device": "tpu"}, {"num_beams": 0},
                                    {"max_text_tokens_per_segment": 5}, {"temperature": 0},
                                    {"guard_sec_per_syllable": 0.1}, {"guard_base_s": -1}])
def test_invalid_params(params: dict[str, Any]) -> None:
    with pytest.raises(AdapterError) as ei:
        registry.create("tts", "indextts25_vi", {"model_dir": "/x", **params})
    assert ei.value.code == "INVALID_ADAPTER_PARAMS"


def test_lang_param_only_vi() -> None:
    with pytest.raises(AdapterError) as ei:
        it.IndexTTS25Base("/x", lang="en")
    assert ei.value.code == "INVALID_ADAPTER_PARAMS"


def test_missing_checkpoint_is_model_load_failed(tmp_path: Path) -> None:
    for cls in (it.IndexTTS2Vi, it.IndexTTS25Vi):
        adapter = cls(str(tmp_path / "khong-co"))
        with pytest.raises(AdapterError) as ei:
            adapter.load()
        assert ei.value.code == "MODEL_LOAD_FAILED"
    (tmp_path / "m").mkdir()
    (tmp_path / "m" / "config.yaml").write_text("gpt: {}\n")
    with pytest.raises(AdapterError) as ei:
        it.IndexTTS25Vi(str(tmp_path / "m")).load()
    assert ei.value.code == "MODEL_LOAD_FAILED" and "gpt.pth" in str(ei.value)


# ---- front-end văn bản, chia token, cắt lặng ----

def test_prepare_text_matches_training_frontend() -> None:
    raw = "Tôi có 25 quả táo, giá 3,5 triệu.  "
    out = it.prepare_text(raw)
    assert out == "tôi có hai mươi lăm quả táo, giá ba phẩy năm triệu."
    assert it.prepare_text(out) == out                                   # luỹ đẳng
    decomposed = "Tiếng Việt"                      # NFD
    assert it.prepare_text(decomposed) == "tiếng việt"
    assert it.prepare_text("Ừ.") == "ừ."
    assert it.prepare_text("Năm 2024", vi_normalize=False, lowercase=False) == "Năm 2024"


def test_count_syllables() -> None:
    assert it.count_syllables("ừ.") == 1
    assert it.count_syllables("người ta khuya quá, giường ngoài kia.") == 7      # mỗi từ tiếng Việt một cụm
    assert it.count_syllables("aerosmith đã hủy buổi diễn") == 3 + 4     # từ mượn: đếm cụm nguyên âm
    assert it.count_syllables("internet springboks") == 3 + 2
    assert it.count_syllables("tp hcm") == 2 + 3                                 # viết tắt: từng chữ cái
    assert it.count_syllables(" ... ") == 0


def test_token_rates() -> None:
    assert it.token_rate("2.0") == pytest.approx(50.08, abs=0.01)
    assert it.token_rate("2.5") == pytest.approx(25.04, abs=0.01)
    with pytest.raises(AdapterError):
        it.token_rate("3.0")


def test_allocate_tokens_single_and_multi_segment() -> None:
    assert it.allocate_tokens(3.0, 25.0, [12], 0.2) == [75]
    parts = it.allocate_tokens(6.2, 25.0, [30, 10], 0.2)               # 6,0 s lời sau khi trừ 0,2 s lặng
    assert sum(parts) == 150 and parts == [113, 37]
    tiny = it.allocate_tokens(0.1, 50.0, [3, 3, 3], 0.2)               # min_tokens mỗi đoạn
    assert tiny == [it.MIN_SEGMENT_TOKENS] * 3
    with pytest.raises(AdapterError) as ei:
        it.allocate_tokens(0.0, 25.0, [1], 0.2)
    assert ei.value.code == "INVALID_TARGET_DURATION"


def test_trim_edges_keeps_at_most_keep_s() -> None:
    sr = 22050
    tone = 0.3 * np.sin(2 * np.pi * 220 * np.arange(sr) / sr).astype(np.float32)
    wav = np.concatenate([np.zeros(sr), tone, np.zeros(sr)]).astype(np.float32)
    out = it.trim_edges(wav, sr, keep_s=0.2)
    assert 1.35 <= out.size / sr <= 1.45
    silent = np.zeros(1000, np.float32)
    assert it.trim_edges(silent, sr) is silent


# ---- synthesize với model giả (không cần torch) ----

class _FakeModel:
    """Thay cho IndexTTS2 đã nạp: trả 1 s lời giữa 0,5 s lặng mỗi bên, ghi lại tham số infer."""

    stop_mel_token = 8193

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.cache_spk_audio_prompt: str | None = None
        self.cache_emo_audio_prompt: str | None = None


def _fake_adapter(cls: type, monkeypatch: pytest.MonkeyPatch, seconds: float = 1.0, **params: Any) -> Any:
    adapter = cls("/khong-co", **params)
    fake = _FakeModel()
    adapter._tts = fake
    sr = it.SAMPLE_RATE

    def infer(ref: str, text: str, speed: float, gen: dict[str, Any]) -> np.ndarray:
        plan = adapter._rt.plan
        fake.calls.append({"ref": ref, "text": text, "speed": speed, "gen": dict(gen),
                           "plan": list(plan.tokens) if plan and not plan.guard else None,
                           "caps": list(plan.caps) if plan else None, "guard": bool(plan and plan.guard),
                           "mins": list(plan.mins) if plan else None,
                           "slots": list(plan.slots) if plan else None, "fit": bool(plan and plan.fit),
                           "factor": adapter._rt.duration_factor})
        voiced = 0.3 * np.sin(2 * np.pi * 200 * np.arange(int(seconds * sr / speed)) / sr)
        return np.concatenate([np.zeros(sr // 2), voiced, np.zeros(sr // 2)]).astype(np.float32)

    monkeypatch.setattr(adapter, "_infer", infer)
    monkeypatch.setattr(adapter, "_segment_weights", lambda text: [max(1, len(text) // 4)])
    return adapter


@pytest.fixture
def ref_wav() -> Path:
    return MEDIA / "vi_ref_6s.wav"


def test_synthesize_writes_trimmed_pcm16(monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
                                         ref_wav: Path) -> None:
    adapter = _fake_adapter(it.IndexTTS25Vi, monkeypatch)
    res = adapter.synthesize(TTSRequest(text="Năm 2024 TRỜI đẹp.", out_path=tmp_path / "a.wav",
                                        ref=VoiceRef(ref_wav, lang="en"), seed=7))
    info = sf.info(str(res.wav_path))
    assert (info.samplerate, info.channels, info.subtype) == (it.SAMPLE_RATE, 1, "PCM_16")
    assert res.duration == pytest.approx(1.4, abs=0.05)                  # 0,5 s lặng mỗi bên -> 0,2 s
    call = adapter._tts.calls[0]
    assert call["text"] == "năm hai nghìn không trăm hai mươi tư trời đẹp."
    assert call["ref"] == str(ref_wav.resolve()) and call["plan"] is None
    # NONE: trần sinh (0,4 + 0,5 × 10 âm tiết) × 25,04 = 135 token (docs/adr/0733)
    assert call["guard"] is True and call["caps"] == [135]
    assert call["gen"]["max_mel_tokens"] == 137 and call["gen"]["num_beams"] == 3
    assert res.meta["guard_tokens"] == 135
    assert res.meta["cross_lingual"] is True and res.meta["raw_seconds"] == pytest.approx(2.0, abs=0.01)


def test_text_case_follows_checkpoint_training(monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
                                              ref_wav: Path, cfg: dict[str, Any]) -> None:
    """2.0 (dinhthuan) giữ chữ hoa/thường để tokenizer upstream đổi CHỮ HOA như lúc huấn luyện; 2.5 đổi chữ
    thường như dữ liệu fine-tune. Cả hai đều qua normalize_vi (docs/adr/0731)."""
    assert it.IndexTTS2Vi("/x").lowercase is False and it.IndexTTS25Vi("/x").lowercase is True
    assert it.IndexTTS2Vi("/x", lowercase=True).lowercase is True
    assert registry.create_from_config("tts", _block(cfg, "indextts2_vi")).lowercase is False
    text = "Anh có 2 quả táo."
    v2 = _fake_adapter(it.IndexTTS2Vi, monkeypatch)
    v2.synthesize(TTSRequest(text=text, out_path=tmp_path / "a.wav", ref=VoiceRef(ref_wav)))
    assert v2._tts.calls[0]["text"] == "Anh có hai quả táo."
    v25 = _fake_adapter(it.IndexTTS25Vi, monkeypatch)
    v25.synthesize(TTSRequest(text=text, out_path=tmp_path / "b.wav", ref=VoiceRef(ref_wav)))
    assert v25._tts.calls[0]["text"] == "anh có hai quả táo."


def test_length_guard_for_none_and_speed(monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
                                         ref_wav: Path) -> None:
    """Trần sinh không phụ thuộc speed (SPEED đổi độ dài ở S2M); 2.0 dùng 50,08 token/giây; tắt
    length_guard thì infer sinh tự do tới max_mel_tokens."""
    v25 = _fake_adapter(it.IndexTTS25Vi, monkeypatch)
    for i, speed in enumerate((1.0, 1.25)):
        v25.synthesize(TTSRequest(text="Ừ.", out_path=tmp_path / f"u{i}.wav", ref=VoiceRef(ref_wav),
                                  control=DC.SPEED, speed=speed))
        assert v25._tts.calls[-1]["caps"] == [23]                             # 0,9 s × 25,04
    v2 = _fake_adapter(it.IndexTTS2Vi, monkeypatch)
    v2.synthesize(TTSRequest(text="Ừ.", out_path=tmp_path / "v2.wav", ref=VoiceRef(ref_wav)))
    assert v2._tts.calls[-1]["caps"] == [45] and v2._tts.calls[-1]["gen"]["max_mel_tokens"] == 47
    off = _fake_adapter(it.IndexTTS25Vi, monkeypatch, length_guard=False)
    res = off.synthesize(TTSRequest(text="Ừ.", out_path=tmp_path / "off.wav", ref=VoiceRef(ref_wav)))
    assert off._tts.calls[-1]["caps"] is None and off._tts.calls[-1]["gen"]["max_mel_tokens"] == 1500
    assert "guard_tokens" not in res.meta
    short = _fake_adapter(it.IndexTTS25Vi, monkeypatch, max_mel_tokens=100)
    short.synthesize(TTSRequest(text="một " * 40, out_path=tmp_path / "long.wav", ref=VoiceRef(ref_wav)))
    assert short._tts.calls[-1]["caps"] == [100]                              # không vượt max_mel_tokens


def test_speed_maps_to_duration_factor(monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
                                       ref_wav: Path) -> None:
    adapter = _fake_adapter(it.IndexTTS25Vi, monkeypatch)
    res = adapter.synthesize(TTSRequest(text="xin chào", out_path=tmp_path / "s.wav", ref=VoiceRef(ref_wav),
                                        control=DC.SPEED, speed=1.25))
    assert adapter._tts.calls[0]["speed"] == 1.25 and res.speed == 1.25
    assert res.meta["duration_factor_applied"] == pytest.approx(0.8)
    with pytest.raises(AdapterError) as ei:
        adapter.synthesize(TTSRequest(text="xin chào", out_path=tmp_path / "x.wav", ref=VoiceRef(ref_wav),
                                      control=DC.SPEED, speed=2.5))
    assert ei.value.code == "INVALID_DURATION_FACTOR"


def test_tokens_builds_forced_stop_plan(monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
                                        ref_wav: Path) -> None:
    adapter = _fake_adapter(it.IndexTTS25Vi, monkeypatch)
    res = adapter.synthesize(TTSRequest(text="sao giờ anh mới tới", out_path=tmp_path / "t.wav",
                                        ref=VoiceRef(ref_wav), control=DC.TOKENS, target_duration=3.0))
    call = adapter._tts.calls[0]
    assert call["plan"] == [75] and call["gen"]["max_mel_tokens"] == 99     # cap floor(T × 1,3) = 97, +2
    assert call["caps"] == [97]                                              # nén tối đa 97 / 75 <= 1,3
    assert res.meta["tokens_target"] == 75 and res.meta["duration_embedding"] is False
    assert res.meta["overflow"] == "compress" and res.meta["s2m_speedup"] == 1.0   # model giả: không qua S2M
    trunc = _fake_adapter(it.IndexTTS25Vi, monkeypatch, overflow="truncate")
    trunc.synthesize(TTSRequest(text="sao giờ anh mới tới", out_path=tmp_path / "t2.wav",
                                ref=VoiceRef(ref_wav), control=DC.TOKENS, target_duration=3.0))
    assert trunc._tts.calls[0]["gen"]["max_mel_tokens"] == 77
    assert adapter._rt.plan is None          # kế hoạch chỉ sống trong một lần infer
    with pytest.raises(AdapterError) as ei:
        adapter.synthesize(TTSRequest(text="a", out_path=tmp_path / "u.wav", ref=VoiceRef(ref_wav),
                                      control=DC.TOKENS, target_duration=None))
    assert ei.value.code == "INVALID_TARGET_DURATION"


def test_tokens_with_estimate_builds_fit_plan(monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
                                              ref_wav: Path) -> None:
    """Chế độ vừa khe (docs/adr/0996): target_duration là khe, extra natural_estimate là ước lượng E. Chặn
    dừng trước 0,6 × E, trần 2,2 × E + 1 s (không phụ thuộc khe), số token của khe để nén phần vượt."""
    adapter = _fake_adapter(it.IndexTTS25Vi, monkeypatch)
    res = adapter.synthesize(TTSRequest(text="sao giờ anh mới tới", out_path=tmp_path / "f.wav",
                                        ref=VoiceRef(ref_wav), control=DC.TOKENS, target_duration=3.0,
                                        extra={"natural_estimate": 2.0}))
    call = adapter._tts.calls[0]
    # khe 3,0 s = 75 token, E 2,0 s = 50, chặn round(0,6 × 50) = 30, trần (2,2 × 2 + 1) × 25,04 = 135
    assert call["fit"] is True and call["slots"] == [75] and call["mins"] == [30] and call["caps"] == [135]
    assert call["plan"] == [50] and call["gen"]["max_mel_tokens"] == 137
    assert res.meta["fit"] == "slot" and res.meta["tokens_target"] == 75 and res.meta["tokens_estimate"] == 50
    assert res.meta["tokens_min"] == 30 and res.meta["tokens_cap"] == 135 and res.meta["capped"] is False
    # khe rất dài so với câu ("Tôi có những ký ức này." trong khe 15 s): trần theo E, không nói lan man hết
    # khe
    adapter.synthesize(TTSRequest(text="tôi có những ký ức này", out_path=tmp_path / "g.wav",
                                  ref=VoiceRef(ref_wav), control=DC.TOKENS, target_duration=15.0,
                                  extra={"natural_estimate": 1.44}))
    assert adapter._tts.calls[-1]["slots"] == [376] and adapter._tts.calls[-1]["caps"] == [104]
    # khe ngắn hơn ước lượng: trần vẫn theo E (câu dài được nói hết, không bị cắt ở khe × 1,3)
    adapter.synthesize(TTSRequest(text="và họ đã chết", out_path=tmp_path / "h.wav", ref=VoiceRef(ref_wav),
                                  control=DC.TOKENS, target_duration=1.2, extra={"natural_estimate": 0.96}))
    last = adapter._tts.calls[-1]
    assert last["slots"] == [30] and last["mins"] == [14] and last["caps"] == [78]
    assert last["caps"][0] > 30 * 1.3
    trunc = _fake_adapter(it.IndexTTS25Vi, monkeypatch, overflow="truncate")
    trunc.synthesize(TTSRequest(text="sao giờ anh mới tới", out_path=tmp_path / "t.wav",
                                ref=VoiceRef(ref_wav), control=DC.TOKENS, target_duration=3.0,
                                extra={"natural_estimate": 2.0}))
    assert trunc._tts.calls[0]["caps"] == [75]                               # truncate: trần = khe
    short = _fake_adapter(it.IndexTTS25Vi, monkeypatch, max_mel_tokens=100)
    short.synthesize(TTSRequest(text="sao giờ anh mới tới", out_path=tmp_path / "m.wav",
                                ref=VoiceRef(ref_wav), control=DC.TOKENS, target_duration=3.0,
                                extra={"natural_estimate": 2.0}))
    assert short._tts.calls[0]["caps"] == [100]                              # không quá max_mel_tokens
    v2 = _fake_adapter(it.IndexTTS2Vi, monkeypatch)                          # 2.0: 50,08 token/giây
    v2.synthesize(TTSRequest(text="sao giờ anh mới tới", out_path=tmp_path / "v2.wav", ref=VoiceRef(ref_wav),
                             control=DC.TOKENS, target_duration=3.0, extra={"natural_estimate": 2.0}))
    assert v2._tts.calls[0]["slots"] == [150] and v2._tts.calls[0]["mins"] == [60]
    assert v2._tts.calls[0]["caps"] == [270]
    for bad in ({"min_stop_ratio": 1.5}, {"fit_guard_ratio": 1.0}, {"fit_guard_s": -1.0}):
        with pytest.raises(AdapterError) as ei:
            it.IndexTTS25Vi("/x", **bad)
        assert ei.value.code == "INVALID_ADAPTER_PARAMS"


def test_fit_plan_splits_slot_estimate_and_guard_per_segment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
                                                             ref_wav: Path) -> None:
    adapter = _fake_adapter(it.IndexTTS25Vi, monkeypatch)
    monkeypatch.setattr(adapter, "_segment_weights", lambda text: [30, 10])
    adapter.synthesize(TTSRequest(text="câu dài hai đoạn", out_path=tmp_path / "s.wav", ref=VoiceRef(ref_wav),
                                  control=DC.TOKENS, target_duration=4.2, extra={"natural_estimate": 3.0}))
    call = adapter._tts.calls[0]
    # khe: (4,2 - 0,2 lặng giữa đoạn) × 25,04 = 100 -> 75 + 25; E: (3,0 - 0,2) × 25,04 = 70 -> 52,5 + 17,5 ->
    # 53 + 17 (phần dư bằng nhau: đoạn đầu); mức chặn round(0,6 × E); trần (2,2 × 3 + 1) × 25,04 = 190 -> 143
    # + 47
    assert call["slots"] == [75, 25] and call["plan"] == [53, 17] and call["mins"] == [32, 10]
    assert call["caps"] == [143, 47] and sum(call["caps"]) == 190


def test_level3_without_embedding_falls_back(monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
                                             ref_wav: Path) -> None:
    adapter = _fake_adapter(it.IndexTTS25Vi, monkeypatch)
    res = adapter.synthesize(TTSRequest(text="đi thôi", out_path=tmp_path / "m3.wav", ref=VoiceRef(ref_wav),
                                        control=DC.TOKENS, target_duration=1.0, use_duration_embedding=True))
    assert res.meta["duration_embedding"] is False and res.meta["duration_level_fallback"] == 2
    assert adapter._tts.calls[0]["plan"] == [25]


def test_request_errors(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, ref_wav: Path) -> None:
    v2 = _fake_adapter(it.IndexTTS2Vi, monkeypatch)
    cases = [
        (TTSRequest(text="hello", out_path=tmp_path / "1.wav", lang="en", ref=VoiceRef(ref_wav)),
         "LANGUAGE_NOT_SUPPORTED"),
        (TTSRequest(text="xin chào", out_path=tmp_path / "2.wav", ref=VoiceRef(ref_wav), control=DC.SPEED,
                    speed=1.1), "DURATION_CONTROL_UNSUPPORTED"),
        (TTSRequest(text="xin chào", out_path=tmp_path / "3.wav", ref=VoiceRef(ref_wav),
                    control=DC.TOTAL_DURATION, target_duration=2.0), "DURATION_CONTROL_UNSUPPORTED"),
        (TTSRequest(text="xin chào", out_path=tmp_path / "4.wav", ref=None), "TTS_FAILED"),
        (TTSRequest(text="xin chào", out_path=tmp_path / "5.wav", ref=VoiceRef(tmp_path / "khong.wav")),
         "TTS_FAILED"),
        (TTSRequest(text=" ... ", out_path=tmp_path / "6.wav", ref=VoiceRef(ref_wav)), "TTS_FAILED"),
    ]
    for req, code in cases:
        with pytest.raises(AdapterError) as ei:
            v2.synthesize(req)
        assert ei.value.code == code, req
    with pytest.raises(AdapterError) as ei:
        it.IndexTTS2Vi("/x").synthesize(TTSRequest(text="a", out_path=tmp_path / "7.wav"))
    assert ei.value.code == "MODEL_NOT_LOADED"


def test_emotion_ref_passed_as_emo_audio_prompt(monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
                                                ref_wav: Path) -> None:
    """docs/adr/1020: extra emotion_ref, emotion_alpha thành emo_audio_prompt, emo_alpha của infer; mẫu giọng
    giữ nguyên; alpha 0 hay không có khoá thì không gửi mẫu cảm xúc (upstream lấy cảm xúc từ mẫu giọng)."""
    emo = tmp_path / "emo" / "3.wav"
    emo.parent.mkdir()
    emo.write_bytes(ref_wav.read_bytes())
    for cls in (it.IndexTTS2Vi, it.IndexTTS25Vi):
        adapter = _fake_adapter(cls, monkeypatch)
        res = adapter.synthesize(TTSRequest(text="trời ơi!", out_path=tmp_path / "a.wav",
                                            ref=VoiceRef(ref_wav),
                                            extra={"emotion_ref": str(emo), "emotion_alpha": 0.7}))
        call = adapter._tts.calls[-1]
        assert call["ref"] == str(ref_wav.resolve())
        assert call["gen"]["emo_audio_prompt"] == str(emo.resolve()) and call["gen"]["emo_alpha"] == 0.7
        assert res.meta["emo_alpha"] == 0.7
        adapter.synthesize(TTSRequest(text="trời ơi!", out_path=tmp_path / "b.wav", ref=VoiceRef(ref_wav),
                                      extra={"emotion_ref": str(emo), "emotion_alpha": 0.0}))
        adapter.synthesize(TTSRequest(text="trời ơi!", out_path=tmp_path / "c.wav", ref=VoiceRef(ref_wav)))
        for call in adapter._tts.calls[-2:]:
            assert "emo_audio_prompt" not in call["gen"] and "emo_alpha" not in call["gen"]
    adapter = _fake_adapter(it.IndexTTS25Vi, monkeypatch)
    with pytest.raises(AdapterError) as ei:
        adapter.synthesize(TTSRequest(text="một", out_path=tmp_path / "d.wav", ref=VoiceRef(ref_wav),
                                      extra={"emotion_ref": str(tmp_path / "khong-co.wav")}))
    assert ei.value.code == "TTS_FAILED"
    for bad in (1.5, -0.1, True, "0.5"):
        with pytest.raises(AdapterError) as ei:
            adapter.synthesize(TTSRequest(text="một", out_path=tmp_path / "e.wav", ref=VoiceRef(ref_wav),
                                          extra={"emotion_ref": str(emo), "emotion_alpha": bad}))
        assert ei.value.code == "INVALID_ADAPTER_PARAMS"


def test_generation_overrides_for_retake(monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
                                         ref_wav: Path) -> None:
    """docs/adr/1027: extra generation đổi tham số lấy mẫu của riêng lần sinh đó, ghi vào meta; lần sau trở
    lại mặc định; khoá lạ hay giá trị ngoài khoảng báo INVALID_ADAPTER_PARAMS."""
    adapter = _fake_adapter(it.IndexTTS25Vi, monkeypatch)
    default_t = adapter.generation["temperature"]
    res = adapter.synthesize(TTSRequest(text="một", out_path=tmp_path / "a.wav", ref=VoiceRef(ref_wav),
                                        extra={"generation": {"temperature": 0.5, "top_k": 10}}))
    gen = adapter._tts.calls[-1]["gen"]
    assert gen["temperature"] == 0.5 and gen["top_k"] == 10
    assert res.meta["generation"] == {"temperature": 0.5, "top_k": 10}
    res = adapter.synthesize(TTSRequest(text="hai", out_path=tmp_path / "b.wav", ref=VoiceRef(ref_wav)))
    assert adapter._tts.calls[-1]["gen"]["temperature"] == default_t and "generation" not in res.meta
    for bad in ({"temperature": 0}, {"temperature": 3.0}, {"top_p": 1.5}, {"top_k": 2.5}, {"num_beams": 1},
                {"temperature": True}, "nóng"):
        with pytest.raises(AdapterError) as ei:
            adapter.synthesize(TTSRequest(text="ba", out_path=tmp_path / "c.wav", ref=VoiceRef(ref_wav),
                                          extra={"generation": bad}))
        assert ei.value.code == "INVALID_ADAPTER_PARAMS", bad


def test_stale_ref_cache_is_invalidated(monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
                                        ref_wav: Path) -> None:
    adapter = _fake_adapter(it.IndexTTS25Vi, monkeypatch)
    ref = tmp_path / "SPK_0.wav"
    ref.write_bytes(ref_wav.read_bytes())
    adapter.synthesize(TTSRequest(text="một", out_path=tmp_path / "a.wav", ref=VoiceRef(ref)))
    adapter._tts.cache_spk_audio_prompt = str(ref.resolve())
    adapter._tts.cache_emo_audio_prompt = str(ref.resolve())
    data, sr = sf.read(str(ref))
    sf.write(str(ref), data[: len(data) // 2], sr)                         # đổi giọng mẫu, cùng đường dẫn
    os.utime(ref, ns=(1, 1))
    adapter.synthesize(TTSRequest(text="hai", out_path=tmp_path / "b.wav", ref=VoiceRef(ref)))
    assert adapter._tts.cache_spk_audio_prompt is None and adapter._tts.cache_emo_audio_prompt is None


def test_low_vram_weights_follow_infer_chunks(monkeypatch: pytest.MonkeyPatch) -> None:
    """GPU < 10 GB: infer_v2_5 tách câu theo dấu câu (<= 40 ký tự) rồi mới chia đoạn theo token; kế hoạch T
    phải có đúng một phần tử cho mỗi lần generate theo cùng thứ tự."""
    adapter = it.IndexTTS25Vi("/khong-co")
    chunks: list[str] = []

    def split_punct(text: str, max_chars: int = 40) -> list[str]:
        assert max_chars == 40
        return [p for p in text.split("|")]

    adapter._tts = SimpleNamespace(low_vram=True, split_text_by_punctuation=split_punct)
    monkeypatch.setattr(adapter, "_chunk_weights", lambda t: chunks.append(t) or [len(t)])
    text = "a" * 30 + "|" + "b" * 25
    assert adapter._segment_weights(text) == [30, 25] and chunks == ["a" * 30, "b" * 25]
    chunks.clear()
    assert adapter._segment_weights("ngắn|gọn") == [8] and chunks == ["ngắn|gọn"]   # <= 40 ký tự: một khối
    adapter._tts.low_vram = False
    chunks.clear()
    assert adapter._segment_weights(text) == [len(text)] and chunks == [text]


def test_to_float_shapes() -> None:
    data = (np.ones((100, 1)) * 16384).astype(np.int16)
    out = it._IndexTTSBase._to_float((22050, data))
    assert out is not None and out.shape == (100,) and out[0] == pytest.approx(0.5)
    assert it._IndexTTSBase._to_float(None) is None
    with pytest.raises(AdapterError):
        it._IndexTTSBase._to_float((24000, data))


# ---- ép dừng và các hàm bọc (cần torch + transformers: venv indextts) ----

class _TinyGenerator:
    """GPT giả: mỗi bước cho logits ưu tiên stop sau `natural` bước (chỉ trong `window` bước nếu có: giống
    model bị chặn dừng ở chỗ kết thúc rồi sinh tiếp âm vô nghĩa); chạy các LogitsProcessor như HF."""

    def __init__(self, torch: Any, natural: int, vocab: int = 16, stop: int = 15,
                 window: int | None = None) -> None:
        self.torch, self.natural, self.vocab, self.stop = torch, natural, vocab, stop
        self.window = window

    def generate(self, inputs: Any, *, max_length: int, logits_processor: Any = None, **_: Any) -> Any:
        torch = self.torch
        ids = inputs.clone()
        while ids.shape[1] < max_length:
            step = ids.shape[1] - inputs.shape[1]
            scores = torch.zeros(ids.shape[0], self.vocab)
            scores[:, step % 5] = 1.0
            if step >= self.natural and (self.window is None or step < self.natural + self.window):
                scores[:, self.stop] = 5.0
            for proc in logits_processor or []:
                scores = proc(ids, scores)
            nxt = scores.argmax(-1, keepdim=True)
            ids = torch.cat([ids, nxt], dim=1)
            if bool((nxt == self.stop).all()):
                break
        return ids


def _hooked(torch: Any, natural: int, patch_speed: bool = False, emb: Any = None, regulate: bool = False,
            marker: str = "gpt_layer", window: int | None = None) -> tuple[Any, Any, Any]:
    calls: dict[str, Any] = {"prepare": [], "regulator": []}
    gen = _TinyGenerator(torch, natural, window=window)

    def prepare(conds: Any, text: Any, langs: Any = None) -> Any:
        calls["prepare"].append(conds.clone())
        return conds

    class _Mod(torch.nn.Module):
        def __init__(self, name: str) -> None:
            super().__init__()
            self.name = name

        def forward(self, x: Any, ylens: Any = None, **_: Any) -> Any:
            if self.name == "length_regulator":
                calls["regulator"].append(int(ylens[0]))
            return x

    tts = SimpleNamespace(
        gpt=SimpleNamespace(inference_model=gen, prepare_gpt_inputs=prepare),
        semantic_codec=SimpleNamespace(decode=lambda codes: codes),
        s2mel=SimpleNamespace(models={"gpt_layer": _Mod("gpt_layer"),
                                      "length_regulator": _Mod("length_regulator")}))
    rt = it._Runtime(stop_token=gen.stop)
    it._install_hooks(tts, rt, patch_speed=patch_speed, duration_emb=emb, regulate=regulate, marker=marker)
    return tts, rt, calls


@pytest.mark.parametrize("natural,target", [(4, 10), (20, 10), (10, 10)])
def test_forced_stop_stops_exactly_at_t(natural: int, target: int) -> None:
    torch = pytest.importorskip("torch")
    pytest.importorskip("transformers")
    tts, rt, _ = _hooked(torch, natural)
    rt.plan = it._Plan(tokens=deque([target]))
    inputs = torch.ones(3, 7, dtype=torch.long)                             # 3 beam như num_beams=3
    out = tts.gpt.inference_model.generate(inputs, max_length=500)
    codes = out[:, 7:]
    assert codes.shape[1] == target + 1 and bool((codes[:, -1] == 15).all())
    assert not bool((codes[:, :-1] == 15).any())                             # không dừng sớm
    assert rt.plan.used == [target] and rt.plan.generated == [target + 1]
    assert rt.plan.natural == [natural if natural < target else None]


@pytest.mark.parametrize("marker", ["semantic_codec", "gpt_layer"])     # 2.5, 2.0
@pytest.mark.parametrize("natural,target,generated,scale", [
    (4, 10, 10, 1.0),      # tự nhiên ngắn hơn T: chặn dừng tới T, không nén
    (14, 10, 14, 10 / 14),  # dài hơn T trong giới hạn: nói hết rồi S2M nén về T
    (30, 10, 15, 10 / 15),  # dài hơn T × 1,5: ép dừng tại 15, nén 2/3 (mất phần còn lại)
])
def test_compress_overflow_lets_model_finish_then_scales_s2m(natural: int, target: int, generated: int,
                                                              scale: float, marker: str) -> None:
    torch = pytest.importorskip("torch")
    pytest.importorskip("transformers")
    tts, rt, calls = _hooked(torch, natural, regulate=True, marker=marker)
    rt.plan = it._Plan(tokens=deque([target]), compress=1.5)
    out = tts.gpt.inference_model.generate(torch.ones(3, 7, dtype=torch.long), max_length=500)
    codes = out[:, 7:]
    assert codes.shape[1] == generated + 1 and bool((codes[:, -1] == 15).all())
    assert rt.plan.scales == [round(scale, 4)] and rt.plan.used == [target]
    models = tts.s2mel.models
    models["length_regulator"](torch.zeros(1), ylens=torch.tensor([172]))   # mẫu giọng: không đổi
    if marker == "gpt_layer":
        models["gpt_layer"](torch.zeros(1))                                  # 2.0: latent của câu sinh
    else:
        tts.semantic_codec.decode(codes)                                     # 2.5: S_infer của câu sinh
    models["length_regulator"](torch.zeros(1), ylens=torch.tensor([generated * 172]))
    assert calls["regulator"] == [172, round(generated * 172 * scale)]
    assert not rt.segment_scales


@pytest.mark.parametrize("natural,cap,generated,capped", [(30, 12, 12, True), (6, 12, 6, False)])
def test_guard_stops_runaway_without_scaling(natural: int, cap: int, generated: int, capped: bool) -> None:
    """Chế độ chặn trần: không chặn stop (T = 0); model không tự dừng thì ép dừng ở trần; không nén S2M."""
    torch = pytest.importorskip("torch")
    pytest.importorskip("transformers")
    tts, rt, calls = _hooked(torch, natural, regulate=True, marker="semantic_codec")
    rt.plan = it._Plan(tokens=deque([0]), caps=deque([cap]), guard=True)
    out = tts.gpt.inference_model.generate(torch.ones(3, 7, dtype=torch.long), max_length=5000)
    codes = out[:, 7:]
    assert codes.shape[1] == generated + 1 and bool((codes[:, -1] == 15).all())
    assert rt.plan.capped == [capped] and rt.plan.scales == [1.0]
    tts.semantic_codec.decode(codes)
    tts.s2mel.models["length_regulator"](torch.zeros(1), ylens=torch.tensor([generated * 172]))
    assert calls["regulator"] == [generated * 172] and not rt.segment_scales


@pytest.mark.parametrize("marker", ["semantic_codec", "gpt_layer"])     # 2.5, 2.0
def test_compress_stops_at_t_when_model_ended_before_t(marker: str) -> None:
    """Model muốn dừng ở bước 4 (stop là argmax trong 2 bước) mà T = 10: bị chặn thì sinh tiếp âm vô nghĩa và
    không tự dừng nữa. Chế độ nén ép dừng ngay tại T, không chạy tới cap rồi nén cả câu (docs/adr/0733)."""
    torch = pytest.importorskip("torch")
    pytest.importorskip("transformers")
    tts, rt, calls = _hooked(torch, natural=4, window=2, regulate=True, marker=marker)
    rt.plan = it._Plan(tokens=deque([10]), compress=1.5)
    out = tts.gpt.inference_model.generate(torch.ones(3, 7, dtype=torch.long), max_length=500)
    codes = out[:, 7:]
    assert codes.shape[1] == 10 + 1 and bool((codes[:, -1] == 15).all())
    assert rt.plan.natural == [4] and rt.plan.scales == [1.0] and rt.plan.capped == [False]
    if marker == "gpt_layer":
        tts.s2mel.models["gpt_layer"](torch.zeros(1))
    else:
        tts.semantic_codec.decode(codes)
    tts.s2mel.models["length_regulator"](torch.zeros(1), ylens=torch.tensor([10 * 172]))
    assert calls["regulator"] == [10 * 172]                                  # không nén
    # Model chưa muốn dừng tới cap (câu tự nhiên dài hơn T × max_compress): ép dừng ở cap rồi nén như cũ
    tts, rt, _ = _hooked(torch, natural=20, window=1, regulate=True, marker=marker)
    rt.plan = it._Plan(tokens=deque([10]), compress=1.5)
    out = tts.gpt.inference_model.generate(torch.ones(3, 7, dtype=torch.long), max_length=500)
    assert out.shape[1] - 7 == 15 + 1 and rt.plan.capped == [True] and rt.plan.scales == [round(10 / 15, 4)]


def test_early_stop_only_for_compress_plans(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ép dừng sớm chỉ ở mức 2 chế độ đúng T khi nén; truncate (cap = T), chế độ vừa khe và chặn trần của
    NONE/SPEED giữ nguyên."""
    torch = pytest.importorskip("torch")
    pytest.importorskip("transformers")
    seen: list[Any] = []
    real = it._forced_stop_processor

    def spy(*args: Any, **kwargs: Any) -> Any:
        seen.append(kwargs.get("early_stop"))
        return real(*args, **kwargs)

    monkeypatch.setattr(it, "_forced_stop_processor", spy)
    tts, rt, _ = _hooked(torch, natural=4)
    for plan in (it._Plan(tokens=deque([10]), compress=1.3), it._Plan(tokens=deque([10]), compress=1.0),
                 it._Plan(tokens=deque([0]), caps=deque([12]), guard=True),
                 _fit(slots=[10], mins=[6], caps=[30])):
        rt.plan = plan
        tts.gpt.inference_model.generate(torch.ones(1, 3, dtype=torch.long), max_length=100)
    assert seen == [True, False, False, False]          # chế độ vừa khe: beam search của upstream tự dừng


def _fit(slots: list[int], mins: list[int], caps: list[int], compress: float = 1.3) -> Any:
    return it._Plan(tokens=deque(slots), mins=deque(mins), caps=deque(caps), slots=deque(slots), fit=True,
                    compress=compress)


@pytest.mark.parametrize("marker", ["semantic_codec", "gpt_layer"])     # 2.5, 2.0
@pytest.mark.parametrize("natural,window,codes,scale,capped", [
    (40, None, 40, 1.0, False),            # tự dừng sau mức chặn, ngắn hơn khe: độ dài tự nhiên, không nén
    (20, None, 30, 1.0, False),            # muốn dừng trước mức chặn 30: dừng ngay khi hết chặn
    (90, None, 90, 75 / 90, False),        # dài hơn khe 75: chỉ nén phần vượt, về đúng khe
    (120, None, 120, 1 / 1.3, False),      # cần nén 1,6 lần: sàn 1 / max_compress (câu dài hơn khe, too_long)
    (300, None, 135, 1 / 1.3, True),       # không tự dừng: ép ở trần 135, meta capped
    (20, 2, 135, 1 / 1.3, True),           # muốn dừng thoáng qua trước mức chặn rồi thôi: không ép dừng sớm
])
def test_fit_mode_stops_naturally_and_compresses_only_overflow(
        natural: int, window: int | None, codes: int, scale: float, capped: bool, marker: str) -> None:
    torch = pytest.importorskip("torch")
    pytest.importorskip("transformers")
    tts, rt, calls = _hooked(torch, natural, regulate=True, marker=marker, window=window)
    rt.plan = _fit(slots=[75], mins=[30], caps=[135])
    out = tts.gpt.inference_model.generate(torch.ones(3, 7, dtype=torch.long), max_length=5000)
    seq = out[:, 7:]
    assert seq.shape[1] == codes + 1 and bool((seq[:, -1] == 15).all())
    assert not bool((seq[:, :30] == 15).any())                              # không dừng trước mức chặn
    assert rt.plan.capped == [capped] and rt.plan.scales == [round(scale, 4)] and rt.plan.used == [30]
    assert rt.plan.min_scale == pytest.approx(scale) and round(1 / rt.plan.min_scale, 4) <= 1.3
    assert rt.plan.natural == [natural if natural < 135 else None]
    if marker == "gpt_layer":
        tts.s2mel.models["gpt_layer"](torch.zeros(1))
    else:
        tts.semantic_codec.decode(seq)
    tts.s2mel.models["length_regulator"](torch.zeros(1), ylens=torch.tensor([codes * 172]))
    assert calls["regulator"] == [round(codes * 172 * scale)] and not rt.segment_scales


def test_fit_mode_carries_unused_slot_to_next_segment() -> None:
    """Câu hai đoạn: đoạn đầu ngắn hơn phần khe của nó thì phần dư cộng cho đoạn sau (không nén đoạn sau khi
    tổng vẫn vừa khe); đoạn đầu đã phải nén thì đoạn sau chỉ còn phần khe của nó."""
    torch = pytest.importorskip("torch")
    pytest.importorskip("transformers")
    tts, rt, _ = _hooked(torch, natural=30, regulate=True)
    gen = tts.gpt.inference_model
    rt.plan = _fit(slots=[40, 40], mins=[10, 10], caps=[100, 100])
    gen.generate(torch.ones(1, 3, dtype=torch.long), max_length=500)       # 30 < 40: dư 10
    gen.natural = 48
    gen.generate(torch.ones(1, 3, dtype=torch.long), max_length=500)       # 48 <= 40 + 10: không nén
    assert rt.plan.scales == [1.0, 1.0] and rt.plan.carry == pytest.approx(2.0)
    rt.plan = _fit(slots=[40, 40], mins=[10, 10], caps=[100, 100])
    gen.natural = 50
    gen.generate(torch.ones(1, 3, dtype=torch.long), max_length=500)       # 50 > 40: nén 0,8, hết dư
    gen.natural = 44
    gen.generate(torch.ones(1, 3, dtype=torch.long), max_length=500)
    assert rt.plan.scales == [0.8, round(40 / 44, 4)]


def test_forced_stop_scores_stay_finite() -> None:
    """Lúc ép dừng, stop được đẩy lên trên token tốt nhất của từng beam (cộng 50) còn các token khác giữ
    nguyên điểm hữu hạn: beam search cần đủ 2 x num_beams ứng viên hữu hạn, xoá hết bằng finfo.min thì
    các beam còn lại đi tiếp bằng token rác và lấy mẫu ra NaN. Stop đã bị chặn (-inf) vẫn dừng được. Trước
    T stop bị chặn bằng -1e9 (hữu hạn, cộng dồn nhiều bước không tràn)."""
    torch = pytest.importorskip("torch")
    pytest.importorskip("transformers")
    proc = it._forced_stop_processor(15, prompt_len=7, n_tokens=3, cap=5)
    scores = torch.log_softmax(torch.randn(3, 16, generator=torch.Generator().manual_seed(0)), dim=-1)
    out = proc(torch.ones(3, 7 + 5, dtype=torch.long), scores.clone())         # bước 5 = cap
    assert bool((out.argmax(dim=-1) == 15).all())
    assert torch.allclose(out[:, 15], scores[:, :15].max(dim=-1).values + 50.0)
    assert torch.equal(out[:, :15], scores[:, :15]) and bool(torch.isfinite(out).all())
    masked = torch.zeros(1, 16)
    masked[0, 15] = float("-inf")
    out = proc(torch.ones(1, 7 + 6, dtype=torch.long), masked)
    assert float(out[0, 15]) == 50.0 and int(out.argmax()) == 15
    before = proc(torch.ones(1, 7 + 1, dtype=torch.long), torch.zeros(1, 16))  # bước 1 < T: chặn stop
    assert float(before[0, 15]) == -1e9 and float(before[0, 0]) == 0.0
    half = proc(torch.ones(1, 7 + 1, dtype=torch.long), torch.zeros(1, 16, dtype=torch.float16))
    assert float(half[0, 15]) == -1e4 and bool(torch.isfinite(half).all())


def test_overflow_param_rules(cfg: dict[str, Any]) -> None:
    """compress là mặc định ở cả 2.0 và 2.5 (2.0 nén bằng hàm bọc length_regulator, không cần bản vá SPEED);
    truncate vẫn chọn được (docs/adr/0733)."""
    assert it.IndexTTS25Vi("/x").overflow == "compress"
    assert it.IndexTTS2Vi("/x").overflow == "compress"
    assert it.IndexTTS2Vi("/x", patch_duration_factor=True).overflow == "compress"
    assert it.IndexTTS25Vi("/x", overflow="truncate").overflow == "truncate"
    for name in NAMES:
        adapter = registry.create_from_config("tts", _block(cfg, name))
        assert adapter.overflow == "compress" and adapter.max_compress == 1.3
    for bad in ({"overflow": "stretch"}, {"max_compress": 3.0}):
        for cls in (it.IndexTTS25Vi, it.IndexTTS2Vi):
            with pytest.raises(AdapterError) as ei:
                cls("/x", **bad)
            assert ei.value.code == "INVALID_ADAPTER_PARAMS"


def test_generate_without_plan_is_untouched() -> None:
    torch = pytest.importorskip("torch")
    pytest.importorskip("transformers")
    tts, rt, _ = _hooked(torch, natural=6)
    out = tts.gpt.inference_model.generate(torch.ones(1, 3, dtype=torch.long), max_length=100)
    assert out.shape[1] == 3 + 7                                             # tự dừng ở bước 6
    rt.plan = it._Plan(tokens=deque([4]))
    tts.gpt.inference_model.generate(torch.ones(1, 3, dtype=torch.long), max_length=100)
    tts.gpt.inference_model.generate(torch.ones(1, 3, dtype=torch.long), max_length=100)
    assert rt.plan.mismatch is True and rt.plan.used == [4]


def test_duration_embedding_goes_into_last_condition_slot() -> None:
    torch = pytest.importorskip("torch")
    pytest.importorskip("transformers")
    emb = torch.arange(40, dtype=torch.float32).reshape(10, 4)
    tts, rt, calls = _hooked(torch, natural=3, emb=emb)
    conds = torch.zeros(1, 3, 4)
    rt.plan = it._Plan(tokens=deque([5, 30]), use_embedding=True)
    tts.gpt.prepare_gpt_inputs(conds, None)
    assert torch.equal(calls["prepare"][-1][0, -1], emb[5])
    assert torch.equal(calls["prepare"][-1][0, 0], conds[0, 0])
    rt.plan.tokens.popleft()
    tts.gpt.prepare_gpt_inputs(conds, None)
    assert torch.equal(calls["prepare"][-1][0, -1], emb[9])                 # T vượt bảng: kẹp hàng cuối
    rt.plan = it._Plan(tokens=deque([5]), use_embedding=False)
    tts.gpt.prepare_gpt_inputs(conds, None)
    assert torch.equal(calls["prepare"][-1], conds)


def test_speed_patch_scales_only_generated_part() -> None:
    torch = pytest.importorskip("torch")
    pytest.importorskip("transformers")
    tts, rt, calls = _hooked(torch, natural=3, patch_speed=True)
    models = tts.s2mel.models
    rt.duration_factor = 0.8
    models["length_regulator"](torch.zeros(1), ylens=torch.tensor([100]))   # mẫu giọng: không đổi
    models["gpt_layer"](torch.zeros(1))
    models["length_regulator"](torch.zeros(1), ylens=torch.tensor([100]))   # câu sinh: × 0,8
    models["length_regulator"](torch.zeros(1), ylens=torch.tensor([100]))
    assert calls["regulator"] == [100, 80, 100]


# ---- model thật (venv indextts, GPU) ----

def _gpu_free_mb() -> int:
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=10, check=True).stdout
        return int(out.split()[0])
    except Exception:
        return 0


@pytest.fixture(scope="module")
def real_adapter(request: pytest.FixtureRequest, cfg: dict[str, Any]) -> Any:
    torch = pytest.importorskip("torch")
    pytest.importorskip("indextts")
    name = request.param
    st = _block(cfg, name)
    model_dir = Path(st["params"]["model_dir"])
    if not (model_dir / "gpt.pth").is_file():
        pytest.skip(f"thiếu checkpoint {model_dir}")
    if not torch.cuda.is_available() or _gpu_free_mb() < 9000:
        pytest.skip("cần GPU còn >= 9 GB trống")
    adapter = registry.create_from_config("tts", st)
    adapter.load()
    yield adapter
    adapter.unload()


@pytest.mark.model
@pytest.mark.parametrize("real_adapter", NAMES, indirect=True)
def test_real_knobs(real_adapter: Any, tmp_path: Path, ref_wav: Path) -> None:
    adapter = real_adapter
    text = "Sao giờ anh mới tới, tôi đợi anh lâu lắm rồi đấy?"
    ref = VoiceRef(ref_wav, lang="vi")
    free = adapter.synthesize(TTSRequest(text=text, out_path=tmp_path / "free.wav", ref=ref, seed=1234))
    again = adapter.synthesize(TTSRequest(text=text, out_path=tmp_path / "again.wav", ref=ref, seed=1234))
    assert abs(free.duration - again.duration) <= 0.012                    # cùng seed, cùng độ dài
    if adapter.name != "indextts25_base":  # 'vi' của 2.5 gốc chưa huấn luyện: không đòi tốc độ đọc
        # 13 âm tiết: đọc đúng chữ thì 1,5–6 s; front-end sai làm model đọc vô nghĩa 9–19 s (docs/adr/0731)
        assert 1.5 <= speech_span(free.wav_path) <= 6.0
    tok = adapter.synthesize(TTSRequest(text=text, out_path=tmp_path / "tok.wav", ref=ref, seed=1234,
                                        control=DC.TOKENS, target_duration=3.0))
    used, n = tok.meta["tokens_used"], tok.meta["n_segments"]
    ratio = adapter.max_compress if adapter.overflow == "compress" else 1.0
    assert used + n <= tok.meta["tokens_generated"] <= int(used * ratio) + 2 * n   # chặn trước T, cap
    assert all(0 < x <= 1.0 for x in tok.meta["s2m_scales"])
    assert tok.meta["s2m_speedup"] == pytest.approx(1.0 / min(tok.meta["s2m_scales"]), abs=1e-3)
    assert tok.meta["s2m_speedup"] <= ratio + 1e-3          # nén không vượt max_compress (làm tròn 4 chữ số)
    file_s = sf.info(str(tok.wav_path)).duration
    assert abs(speech_span(tok.wav_path) - 3.0) <= 0.3 or abs(file_s - 3.0) <= 0.3
    if DC.SPEED in adapter.capabilities.duration_controls:
        fast = adapter.synthesize(TTSRequest(text=text, out_path=tmp_path / "fast.wav", ref=ref, seed=1234,
                                             control=DC.SPEED, speed=1.25))
        assert speech_span(fast.wav_path) <= 0.88 * speech_span(free.wav_path)
