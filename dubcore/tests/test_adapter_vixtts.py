"""Adapter tts.vixtts (capleaf/viXTTS trên fork thinhlpg/TTS 0.1.1).

Phần không cần model chạy ở venv core với model XTTS và torch giả: capabilities theo kế hoạch (clone chỉ cần
file mẫu, chỉ NONE và SPEED), mã lỗi, tách câu, cắt đuôi câu ngắn theo calculate_keep_len chia speed, sửa dấu
câu sau vinorm, nhớ latent theo mẫu, tất định theo seed. vinorm thật kiểm trong venv xtts nếu có. Phần model
thật (@pytest.mark.model) chạy trong venv xtts: SPEED rút ngắn câu, "Ừ." ngắn hơn 1 giây, seed tất định.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import types
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pytest
import soundfile as sf

from dubcore.adapters.tts.vixtts import fix_vinorm_punct, keep_len, split_sentences
from dubcore.core import jobfile, progress, registry
from dubcore.core.audio_utils import speech_span
from dubcore.core.config import default_paths, with_default_options, with_default_run
from dubcore.core.interfaces import AdapterError, TTSAdapter, TTSRequest, VoiceRef, stage_error
from dubcore.core.interfaces import DurationControl as DC
from dubcore.tts.duration import duration_factor_range, supported_duration_modes

SR = 24_000
CKPT = "/data/models/viXTTS"


def make(**kw: Any) -> Any:
    return registry.create("tts", "vixtts", {"checkpoint_dir": CKPT, **kw})


# ---- XTTS giả ----

class FakeXtts:
    """Xtts giả: mỗi từ 0,25 s tiếng (chia speed), thêm 0,6 s "tiếng thừa" ở cuối như README mô tả."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.latent_calls: list[str] = []

    def get_conditioning_latents(self, audio_path: str, **kw: Any) -> tuple[str, str]:
        self.latent_calls.append(audio_path)
        assert kw == {"gpt_cond_len": 12, "gpt_cond_chunk_len": 4, "max_ref_length": 10,
                      "sound_norm_refs": False}
        return f"lat:{audio_path}", f"emb:{audio_path}"

    def inference(self, text: str, language: str, gpt_cond_latent: Any, speaker_embedding: Any,
                  **kw: Any) -> dict[str, Any]:
        self.calls.append({"text": text, "language": language, **kw})
        words = len(text.split())
        n = int(words * 0.25 * SR / kw["speed"])
        rng = np.random.default_rng(int(np.random.randint(0, 2**31 - 1)))   # theo seed toàn cục
        t = np.arange(n) / SR
        body = 0.3 * np.sin(2 * np.pi * 160 * t) * (0.8 + 0.2 * rng.random(n))
        junk = 0.2 * np.sin(2 * np.pi * 400 * np.arange(int(0.6 * SR)) / SR)
        return {"wav": np.concatenate([np.zeros(int(0.05 * SR)), body, junk]).astype(np.float32)}


@pytest.fixture
def fake_torch(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """torch giả: không có CUDA; trả danh sách các lần set_num_threads."""
    threads: list[int] = []
    torch = types.ModuleType("torch")
    torch.manual_seed = lambda seed: np.random.seed(seed % (2**32))  # type: ignore[attr-defined]
    torch.cuda = types.SimpleNamespace(is_available=lambda: False, manual_seed_all=lambda s: None)  # type: ignore[attr-defined]
    torch.set_num_threads = threads.append  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "torch", torch)
    return threads


@pytest.fixture
def tts(fake_torch: list[int]) -> Any:
    adapter = make(use_vinorm=False)
    adapter._model = FakeXtts()
    adapter._config = types.SimpleNamespace(gpt_cond_len=12, gpt_cond_chunk_len=4, max_ref_len=10,
                                            sound_norm_refs=False)
    return adapter


@pytest.fixture
def ref_wav(tmp_path: Path) -> Path:
    t = np.arange(3 * 16_000) / 16_000
    path = tmp_path / "ref.wav"
    sf.write(str(path), (0.3 * np.sin(2 * np.pi * 150 * t)).astype(np.float32), 16_000, subtype="PCM_16")
    return path


def _req(tmp: Path, ref: Path | None, text: str = "Sao giờ anh mới tới, tôi đợi anh lâu lắm rồi đấy?",
         name: str = "out.wav", **kw: Any) -> TTSRequest:
    voice = None if ref is None else VoiceRef(wav_path=ref, text="", lang="en")
    return TTSRequest(text=text, out_path=tmp / name, ref=voice, seed=kw.pop("seed", 1234), **kw)


# ---- capabilities, tham số ----

def test_capabilities_follow_plan() -> None:
    assert registry.get_spec("tts", "vixtts").venv == "xtts"
    tts = make()
    assert isinstance(tts, TTSAdapter)
    caps = tts.capabilities
    assert caps.clone and caps.clone_per_line and not caps.needs_ref_text
    assert set(caps.duration_controls) == {DC.NONE, DC.SPEED}
    assert caps.languages == frozenset({"vi"}) and caps.sample_rate == SR and caps.needs_gpu
    assert supported_duration_modes(caps)[:2] == [1, 2]
    lo, hi = duration_factor_range(caps)
    assert 0.5 <= lo <= hi <= 2.0
    assert "Coqui Public Model License" in caps.license


def test_import_and_create_stay_light() -> None:
    code = ("import sys; from dubcore.core import registry; registry.create('tts', 'vixtts', "
            "{'checkpoint_dir': '/x'}); "
            "print(sorted(m for m in ('torch', 'TTS', 'vinorm') if m in sys.modules))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "[]"


@pytest.mark.parametrize("bad", [{"language": "en"}, {"temperature": 0}, {"top_k": 0}, {"top_p": 1.5},
                                 {"device": "tpu"}, {"device": ""}, {"cpu_threads": 0}, {"top_k": "ba"},
                                 {"temperature": None}, {"khong_co": 1}])
def test_bad_params_are_invalid_adapter_params(bad: dict[str, Any]) -> None:
    with pytest.raises(AdapterError) as ei:
        make(**bad)
    assert ei.value.code == "INVALID_ADAPTER_PARAMS"


def test_cpu_device_needs_no_gpu() -> None:
    cpu = make(device="cpu", cpu_threads=2).capabilities
    assert cpu.needs_gpu is False and cpu.vram_gb == 0.0
    for dev in ("auto", "cuda", "cuda:0"):
        caps = make(device=dev).capabilities
        assert caps.needs_gpu is True and caps.vram_gb > 0


def test_yaml_preset_creates_adapter(pipeline_cfg: dict[str, Any]) -> None:
    st = registry.resolve_stage(pipeline_cfg, "tts", "gpu12", preset="vixtts")
    tts = registry.create_from_config("tts", st)
    assert (tts.temperature, tts.top_k, tts.top_p, tts.repetition_penalty) == (0.3, 30, 0.85, 10.0)
    assert tts.enable_text_splitting and tts.use_vinorm


def test_missing_files_are_model_load_failed(tmp_path: Path) -> None:
    (tmp_path / "config.json").write_text("{}")
    tts = make(checkpoint_dir=str(tmp_path))
    with pytest.raises(AdapterError) as ei:
        tts.load()
    assert ei.value.code == "MODEL_LOAD_FAILED"
    assert "model.pth" in str(ei.value) and "vocab.json" in str(ei.value)


def test_load_keeps_model_although_fork_eval_returns_none(fake_torch: list[int], tmp_path: Path,
                                                          monkeypatch: pytest.MonkeyPatch) -> None:
    """Xtts.eval() của fork trả None và dựng lại GPT suy luận: load() không được gọi nó (lỗi đã gặp với model
    thật: load xong mà synthesize báo MODEL_NOT_LOADED)."""
    for name in ("config.json", "model.pth", "vocab.json"):
        (tmp_path / name).write_text("{}")
    calls: list[str] = []

    class Cfg:
        def load_json(self, path: str) -> None:
            calls.append(f"cfg:{Path(path).name}")

    class Model:
        @staticmethod
        def init_from_config(cfg: Any) -> Model:
            return Model()

        def load_checkpoint(self, cfg: Any, checkpoint_dir: str, use_deepspeed: bool, eval: bool) -> None:
            calls.append(f"ckpt:{checkpoint_dir}:{use_deepspeed}:{eval}")

        def to(self, device: str) -> Model:
            calls.append(f"to:{device}")
            return self

        def eval(self) -> None:   # như fork: không trả self
            calls.append("eval")

    cfg_mod = types.ModuleType("TTS.tts.configs.xtts_config")
    cfg_mod.XttsConfig = Cfg  # type: ignore[attr-defined]
    model_mod = types.ModuleType("TTS.tts.models.xtts")
    model_mod.Xtts = Model  # type: ignore[attr-defined]
    for name in ("TTS", "TTS.tts", "TTS.tts.configs", "TTS.tts.models"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    monkeypatch.setitem(sys.modules, "TTS.tts.configs.xtts_config", cfg_mod)
    monkeypatch.setitem(sys.modules, "TTS.tts.models.xtts", model_mod)
    tts = make(checkpoint_dir=str(tmp_path), use_vinorm=False, cpu_threads=3)
    tts.load()
    assert isinstance(tts._model, Model) and tts._device == "cpu"
    assert calls == ["cfg:config.json", f"ckpt:{tmp_path}:False:True", "to:cpu"]
    assert fake_torch == [3]                       # chạy CPU: giới hạn số luồng (docs/adr/0724)
    tts.load()                                     # nạp lần hai không nạp lại
    assert len(calls) == 3
    tts.unload()
    assert tts._model is None


# ---- mã lỗi ----

def test_error_codes(tts: Any, tmp_path: Path, ref_wav: Path) -> None:
    with pytest.raises(AdapterError) as ei:
        make().synthesize(_req(tmp_path, ref_wav))
    assert ei.value.code == "MODEL_NOT_LOADED"
    cases = [({"lang": "fr"}, "LANGUAGE_NOT_SUPPORTED"),
             ({"control": DC.TOTAL_DURATION, "target_duration": 2.0}, "DURATION_CONTROL_UNSUPPORTED"),
             ({"control": DC.TOKENS, "target_duration": 2.0}, "DURATION_CONTROL_UNSUPPORTED"),
             ({"control": DC.SPEED, "speed": 1.6}, "TTS_FAILED")]
    for kw, code in cases:
        lang = kw.pop("lang", "vi")
        req = _req(tmp_path, ref_wav, **kw)
        req.lang = lang
        with pytest.raises(AdapterError) as ei:
            tts.synthesize(req)
        assert ei.value.code == code, kw
    with pytest.raises(AdapterError) as ei:
        tts.synthesize(_req(tmp_path, None))
    assert ei.value.code == "TTS_FAILED"
    with pytest.raises(AdapterError) as ei:
        tts.synthesize(_req(tmp_path, tmp_path / "khong_co.wav"))
    assert ei.value.code == "TTS_FAILED"
    with pytest.raises(AdapterError) as ei:
        tts.synthesize(_req(tmp_path, ref_wav, text="... !"))
    assert ei.value.code == "EMPTY_AUDIO"
    assert stage_error("tts", ei.value)[0]["code"] == "TTS_FAILED"


def test_ref_text_not_required(tts: Any, tmp_path: Path, ref_wav: Path) -> None:
    res = tts.synthesize(_req(tmp_path, ref_wav))
    assert Path(res.wav_path).is_file() and res.meta["cross_lingual"] is True


# ---- văn bản, cắt đuôi ----

def test_keep_len_follows_demo_and_speed() -> None:
    assert keep_len("ừ.") == 15_000 + 2_000
    assert keep_len("đi thôi nào bạn ơi.") == 13_000 * 5 + 2_000
    assert keep_len("một hai ba bốn năm sáu bảy tám chín mười.") is None
    assert keep_len("ừ.", speed=1.25) == int(17_000 / 1.25)


def test_split_sentences_and_vinorm_punct() -> None:
    assert split_sentences("Đi thôi! Được không? Ừ.") == ["Đi thôi!", "Được không?", "Ừ."]
    assert split_sentences("Một câu, không tách.") == ["Một câu, không tách."]
    assert split_sentences(" ... ") == []
    assert fix_vinorm_punct("Sao giờ anh mới tới , tôi đợi?. ") == "Sao giờ anh mới tới, tôi đợi?"
    assert fix_vinorm_punct('Ừ.. ') == "Ừ."
    assert fix_vinorm_punct('Anh nói "đi" nhé .') == "Anh nói đi nhé."
    assert fix_vinorm_punct("HAI người") == "HAI người"     # không thay "AI" như demo


def test_sentences_short_tail_cut_and_speed(tts: Any, tmp_path: Path, ref_wav: Path) -> None:
    res = tts.synthesize(_req(tmp_path, ref_wav, text="Đi thôi! Được không anh? Ừ."))
    calls = tts._model.calls
    assert [c["text"] for c in calls] == ["Đi thôi!", "Được không anh?", "Ừ."]
    assert all(c["language"] == "vi" and c["temperature"] == 0.3 and c["top_k"] == 30 and c["top_p"] == 0.85
               and c["repetition_penalty"] == 10.0 and c["enable_text_splitting"] is True for c in calls)
    assert res.meta["n_sentences"] == 3 and res.meta["tail_cut_s"] > 0
    short = tts.synthesize(_req(tmp_path, ref_wav, text="Ừ.", name="u.wav"))
    assert speech_span(short.wav_path) < 1.0
    fast = tts.synthesize(_req(tmp_path, ref_wav, text="Ừ.", name="u_fast.wav", control=DC.SPEED, speed=1.25))
    assert tts._model.calls[-1]["speed"] == 1.25
    assert sf.info(str(fast.wav_path)).frames < sf.info(str(short.wav_path)).frames
    no_cut = make(use_vinorm=False, trim_short_tail=False)
    no_cut._model, no_cut._config = tts._model, tts._config
    raw = no_cut.synthesize(_req(tmp_path, ref_wav, text="Ừ.", name="u_raw.wav"))
    assert raw.meta["tail_cut_s"] == 0 and raw.duration > short.duration


def test_long_sentence_not_cut_and_speed_shortens(tts: Any, tmp_path: Path, ref_wav: Path) -> None:
    text = "Hôm qua tôi đi bộ từ nhà ra chợ để mua rau và thịt rồi ghé qua tiệm sách cũ."
    base = tts.synthesize(_req(tmp_path, ref_wav, text=text, name="b.wav", control=DC.SPEED, speed=1.0))
    fast = tts.synthesize(_req(tmp_path, ref_wav, text=text, name="f.wav", control=DC.SPEED, speed=1.25))
    assert base.meta["tail_cut_s"] == 0
    assert speech_span(fast.wav_path) <= 0.88 * speech_span(base.wav_path)
    assert fast.speed == 1.25 and fast.control is DC.SPEED


def test_latents_cached_per_ref_and_seed(tts: Any, tmp_path: Path, ref_wav: Path) -> None:
    a = tts.synthesize(_req(tmp_path, ref_wav, name="a.wav", seed=7))
    b = tts.synthesize(_req(tmp_path, ref_wav, name="b.wav", seed=7))
    c = tts.synthesize(_req(tmp_path, ref_wav, name="c.wav", seed=8))
    assert tts._model.latent_calls == [str(ref_wav)]
    wa, wb, wc = (sf.read(str(r.wav_path))[0] for r in (a, b, c))
    assert np.array_equal(wa, wb) and not np.array_equal(wa, wc)
    info = sf.info(str(a.wav_path))
    assert (info.samplerate, info.channels, info.subtype) == (SR, 1, "PCM_16")
    ref_wav.write_bytes(ref_wav.read_bytes())          # đổi mtime: tính lại latent
    os.utime(ref_wav, ns=(1, 1))
    tts.synthesize(_req(tmp_path, ref_wav, name="d.wav"))
    assert len(tts._model.latent_calls) == 2
    tts.unload()
    assert tts._model is None and tts._latents == {}


def test_edges_trimmed(tts: Any, tmp_path: Path, ref_wav: Path) -> None:
    res = tts.synthesize(_req(tmp_path, ref_wav))
    wav, _ = sf.read(str(res.wav_path))
    voiced = np.flatnonzero(np.abs(wav) > 1e-3)
    assert voiced[0] / SR <= 0.25 and (len(wav) - voiced[-1]) / SR <= 0.25


def test_real_vinorm_in_private_dir() -> None:
    """vinorm thật (venv xtts): chạy trong thư mục riêng, không ghi vào thư mục gói."""
    pytest.importorskip("vinorm")
    from dubcore.adapters.tts.vixtts import _Vinorm

    vn = _Vinorm()
    try:
        before = {p.name: p.stat().st_mtime_ns for p in vn.pkg.iterdir() if p.is_file()}
        out = fix_vinorm_punct(vn("Giá 150.000 đồng lúc 8h30."))
        assert "một trăm năm mươi nghìn đồng" in out and "tám giờ ba mươi" in out and out.endswith(".")
        after = {p.name: p.stat().st_mtime_ns for p in vn.pkg.iterdir() if p.is_file()}
        assert before == after
    finally:
        vn.close()
    assert not vn.workdir.exists()


# ---- khâu tts thật với XTTS giả ----

STAGE_LINES = [   # (giây, lời Việt): câu vừa khe sau khi tăng tốc, câu ngắn "Ừ.", câu dài hơn khe
    (2.9, "Sao giờ anh mới tới, tôi đợi anh lâu lắm rồi đấy?"),
    (1.2, "Ừ."),
    (2.2, "Hôm qua tôi đi bộ từ nhà ra chợ để mua rau và thịt."),
]


def _stage_job(data_dir: Path, ref: Path) -> Path:
    """Job đã duyệt: SPK_0 clone với refs/SPK_0.wav (viXTTS không cần ref_text)."""
    jd = data_dir / "jobs" / "job_7k2m9qxa"
    (jd / "refs").mkdir(parents=True, exist_ok=True)
    (jd / "refs" / "SPK_0.wav").write_bytes(ref.read_bytes())
    segments, t = [], 1.0
    for i, (slot, vi) in enumerate(STAGE_LINES, start=1):
        segments.append({"id": i, "start": t, "end": round(t + slot, 2), "speaker": "SPK_0",
                         "addressee": None, "text": "source line", "words": [], "vi": vi, "vi_edited": False,
                         "vi_max_chars": 60, "tts_stale": False, "tts": None})
        t = round(t + slot + 1.0, 2)
    job = {"job_id": "job_7k2m9qxa", "video": "input/source.mp4", "status": "running", "source_lang": "en",
           "duration": t + 1.0, "options": {"tts": {"adapter": "vixtts", "duration_mode": 2}}, "run_no": 1,
           "run": {"run_no": 1, "from_stage": None, "only_stale": False, "keep_manual_edits": True},
           "speakers": {"SPK_0": {"name": "Nhân vật 1", "voice_mode": "clone", "voice_id": None,
                                  "ref_audio": "refs/SPK_0.wav", "ref_text": "", "ref_lang": "en"}},
           "segments": segments}
    jobfile.save(jd, job)
    return jd


def _stage_cfg(cfg: dict[str, Any], jd: Path, preset: str) -> dict[str, Any]:
    """cfg như dubcore.run dựng cho khâu tts với --preset (paths trỏ vào thư mục dữ liệu của test)."""
    job = jobfile.load(jd)
    st = registry.resolve_stage(cfg, "tts", "gpu12", 0, preset, job.get("options"))
    st["borrow_max_s"] = 0.0   # kiểm luật nén, too_long trên đúng khe; lấn khoảng trống (ADR 1025) test riêng
    data = jd.parents[1]
    return {"interface_version": "1.0", "command": "tts", "stage": "tts", "profile": "gpu12",
            "device": "cuda", "degrade": 0, "oom_level": 0, "adapter": st["adapter"], "preset": preset,
            "job_dir": str(jd), "run": with_default_run(job.get("run"), job.get("run_no")),
            "options": with_default_options(cfg, job.get("options")), "stages": {"tts": st},
            "stages_default": {"tts": st},
            "paths": {**default_paths(cfg), "data_dir": str(data), "jobs_dir": str(data / "jobs"),
                      "voices_dir": str(data / "voices")}}


def test_tts_stage_with_vixtts_preset(fake_torch: list[int], ref_wav: Path, tmp_path: Path,
                                      pipeline_cfg: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
                                      require_ffmpeg: str) -> None:
    """dubcore.tts.stage.run với preset vixtts (XTTS giả, bỏ qua nạp model và vinorm): mức 2 không có núm tự
    khớp nên chạy regenerate bằng SPEED trong [1,0; 1,3], câu vẫn dài hơn khe gắn too_long, "Ừ." được cắt
    đuôi dưới 1 s, job.json hợp lệ theo schema; latent giọng tính một lần cho cả job."""
    from dubcore.adapters.tts.vixtts import ViXTTS
    from dubcore.tts import stage as tts_stage

    model = FakeXtts()

    def fake_load(self: Any) -> None:
        self._model = model
        self._config = types.SimpleNamespace(gpt_cond_len=12, gpt_cond_chunk_len=4, max_ref_len=10,
                                             sound_norm_refs=False)

    monkeypatch.setattr(ViXTTS, "_load", fake_load)
    jd = _stage_job(tmp_path / "data", ref_wav)
    ch = progress.MemoryChannel("tts")
    progress.set_current(ch)
    try:
        tts_stage.run(jd, _stage_cfg(pipeline_cfg, jd, "vixtts"), ch)
    finally:
        progress.set_current(None)
    job = jobfile.load(jd, validate=True)
    assert len(model.latent_calls) == 1
    for seg, (slot, _vi) in zip(job["segments"], STAGE_LINES):
        t = seg["tts"]
        assert t["adapter"] == "vixtts" and t["strategy"] == "regenerate" and t["control"] == "speed"
        assert t["target_duration"] == slot and t["total_speedup"] <= 1.3 + 1e-9
        assert t["meta"]["cross_lingual"] is True and t["meta"]["n_sentences"] == 1
        info = sf.info(str(jd / t["audio"]))
        assert (info.samplerate, info.channels, info.subtype) == (SR, 1, "PCM_16")
    fit, short, long = (s["tts"] for s in job["segments"])
    assert fit["attempts"] == 2 and 1.0 < fit["pre_speed"] <= 1.3 and fit["too_long"] is False
    assert fit["duration"] <= 2.9 * 1.05
    assert short["duration"] < 1.0 and short["attempts"] == 1 and short["meta"]["tail_cut_s"] > 0
    assert long["pre_speed"] == pytest.approx(1.3) and long["too_long"] is True


# ---- model thật (venv xtts) ----

_REAL = r"""
import json, sys
from pathlib import Path
from dubcore.core import registry
from dubcore.core.audio_utils import speech_span
from dubcore.core.interfaces import TTSRequest, VoiceRef, DurationControl as DC
import soundfile as sf
p, out, ref = json.loads(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
if p["device"] == "cuda":   # đã giữ khoá gpu.lock: kiểm lại VRAM trống, thiếu thì chạy CPU
    import subprocess
    try:
        free = int(subprocess.run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                                  capture_output=True, text=True, timeout=20).stdout.split()[0])
    except Exception:
        free = 0
    if free < 9000:
        p.update(device="cpu", cpu_threads=4)
tts = registry.create("tts", "vixtts", p)
tts.load()
voice = VoiceRef(wav_path=Path(ref), text="", lang="vi")
text = "Hôm qua tôi đi bộ từ nhà ra chợ để mua rau và thịt, rồi ghé qua tiệm sách cũ ở đầu phố."
res = {}
for name, txt, kw in [("a", text, {}), ("b", text, {}), ("fast", text, {"control": DC.SPEED, "speed": 1.25}),
                      ("u", "Ừ.", {})]:
    r = tts.synthesize(TTSRequest(text=txt, out_path=out / f"{name}.wav", ref=voice, seed=1234, **kw))
    res[name] = {"span": speech_span(r.wav_path), "dur": r.duration, "sr": r.sample_rate,
                 "frames": sf.info(str(r.wav_path)).frames}
tts.unload()
res["device"] = p["device"]
print(json.dumps(res))
"""


def _gpu_free_mb() -> int:
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=20, check=True)
        return int(out.stdout.split()[0])
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return 0


def _child(python: Path, args: list[str], repo_root: Path, gpu: bool) -> tuple[list[str], dict[str, str]]:
    """Lệnh và môi trường của tiến trình con chạy model thật. Luôn chạy dưới flock .cache/heavy.lock (mỗi
    lúc chỉ một tiến trình nạp model trên cả máy, RAM dùng chung); GPU thêm flock .cache/gpu.lock (GPU dùng
    chung); CPU thì ẩn CUDA và giới hạn luồng (máy bận: torch dùng mọi lõi thì tranh nhau)."""
    env = {**os.environ, "HF_HUB_OFFLINE": "1"}
    cmd = [str(python), "-c", *args]
    lock_dir = repo_root / ".cache"
    lock_dir.mkdir(parents=True, exist_ok=True)
    if gpu and shutil.which("flock"):
        cmd = ["flock", "-w", "3600", str(lock_dir / "gpu.lock"), *cmd]
    elif not gpu:
        env.update(CUDA_VISIBLE_DEVICES="", OMP_NUM_THREADS="4")
    if shutil.which("flock"):
        cmd = ["flock", "-w", "7200", str(lock_dir / "heavy.lock"), *cmd]
    return cmd, env


@pytest.mark.model
@pytest.mark.timeout(7200)   # CPU khi GPU bận: nạp checkpoint và sinh vài câu mất nhiều phút
def test_real_vixtts_speed_and_seed(require_venv: Callable[[str], Path], require_model: Callable[[str], Path],
                                    repo_root: Path, tmp_path: Path) -> None:
    """Chạy GPU (dưới flock .cache/gpu.lock) khi còn >= 9 GB trống, không thì CPU (DUB_TEST_DEVICE=cpu ép
    CPU): cùng seed cùng độ dài, SPEED 1,25 ngắn hơn ít nhất 12 %, "Ừ." dưới 1 s."""
    python = require_venv("xtts")
    ckpt = require_model("viXTTS/model.pth")
    gpu = os.environ.get("DUB_TEST_DEVICE", "auto") != "cpu" and _gpu_free_mb() >= 9000
    ref = repo_root / "dubcore" / "tests" / "fixtures" / "media" / "vi_ref_6s.wav"
    params: dict[str, Any] = {"checkpoint_dir": str(ckpt.parent), "device": "cuda"}
    if not gpu:
        params.update(device="cpu", cpu_threads=4)
    cmd, env = _child(python, [_REAL, json.dumps(params), str(tmp_path), str(ref)], repo_root, gpu)
    proc = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=7200, check=False)
    assert proc.returncode == 0, proc.stderr[-3000:]
    res = json.loads(proc.stdout.strip().splitlines()[-1])
    assert res["a"]["sr"] == SR and abs(res["a"]["frames"] - res["b"]["frames"]) <= 256
    assert 0.1 <= res["a"]["span"] / 22 <= 0.6           # 22 âm tiết
    assert res["fast"]["span"] <= 0.88 * res["a"]["span"]
    assert 0.1 <= res["u"]["span"] < 1.0
