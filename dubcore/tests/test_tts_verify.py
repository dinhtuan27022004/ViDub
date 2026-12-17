"""Nghe lại giọng Việt (dubcore.tts.verify, docs/adr/1014): chuẩn hoá và CER, chọn lần sinh, cấu hình, giám
khảo lỗi không làm hỏng khâu; khâu tts và tác vụ synthesize với TTS mock và giám khảo giả (sinh lại, giữ lần
tốt nhất, seed và hash của lần được giữ, bỏ qua câu không đổi vẫn giữ kết quả, flags.voice_mismatch, metrics);
giám khảo PhoWhisper thật (@pytest.mark.model) trong venv TTS."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any, Callable, Sequence

import pytest
from test_tts_stage import make_cfg, make_job, tts_of

from dubcore.adapters.mock.judge import MockJudge, garble
from dubcore.core import jobfile, progress
from dubcore.core.interfaces import AdapterError, StageError, TTSRequest, TTSResult
from dubcore.core.registry import resolve_stage
from dubcore.tts import stage as tts_stage
from dubcore.tts import verify
from dubcore.tts.verify import (
    JudgeItem,
    Verifier,
    VerifyConfig,
    best_index,
    cer_text,
    edit_distance,
    retake_plan,
    score,
)

# ---- chuẩn hoá và CER ----


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("Có 21 người.", "có hai mươi mốt người"),
        ("Xin chào, các bạn!", "xin chào các bạn"),
        ("Hẹn 8h30 ở TP.HCM", "hẹn tám giờ ba mươi ở thành phố hồ chí minh"),
        ("Hoà bình", "hòa bình"),
        ("Thuỷ thủ khoẻ", "thủy thủ khỏe"),
        ("Lý do kỹ thuật, quý vị", "lí do kĩ thuật quí vị"),
        ("Giảm 15%", "giảm mười lăm phần trăm"),
        ("Ừ, thì... thì!", "ừ thì thì"),
    ],
)
def test_cer_text_ignores_spelling_and_normalization(a: str, b: str) -> None:
    assert cer_text(a) == cer_text(b)
    assert score(a, b).cer == 0.0


def test_cer_text_keeps_real_differences() -> None:
    assert cer_text("tay") == "tay" and cer_text("huy") == "huy" and cer_text("ây") == "ây"
    assert cer_text("Hoà") != cer_text("hoa")      # mất dấu thanh vẫn là lỗi
    assert cer_text("lý") != cer_text("lỳ")


def test_edit_distance_and_score() -> None:
    assert edit_distance("", "") == 0 and edit_distance("abc", "") == 3 and edit_distance("", "ab") == 2
    assert edit_distance("kitten", "sitting") == 3
    c = score("Để tôi yên!", "để tôi.")              # mất chữ cuối: 4 ký tự trên 10
    assert (c.errors, c.ref_chars, c.cer) == (4, 10, pytest.approx(0.4))
    babble = score("Không.", "không không không không")  # ảo giác: CER vượt 1
    assert babble.cer > 1.0 and babble.asr_text == "không không không không"


def test_passed_uses_threshold_and_min_errors() -> None:
    v = Verifier(VerifyConfig(enabled=True, judge="mock", max_cer=0.35, min_errors=3))
    assert v.passed(score("Gì?", "dị."))               # 2 ký tự sai: câu quá ngắn, không đáng sinh lại
    assert not v.passed(score("Chào cậu.", "giao tụ."))
    assert v.passed(score("Tôi mong mọi người biết chuyện.", "tôi mong mọi người đi chuyện"))
    assert not v.passed(score("Tôi mong mọi người biết chuyện.", "tôi mong"))


def test_retake_plan_alternates_seed_and_fallback() -> None:
    assert retake_plan(1234, 1, True) == (1234, False)
    assert retake_plan(1234, 2, True) == (2234, True)
    assert retake_plan(1234, 3, True) == (3234, False)
    assert retake_plan(1234, 2, False) == (2234, False)
    assert retake_plan(None, 1, False) == (None, False) and retake_plan(None, 2, False) == (1000, False)


def test_best_index() -> None:
    assert best_index([0.5, 0.1, 0.3], [False] * 3, [0.0] * 3) == 1
    assert best_index([0.4, 0.401, 0.6], [True, False, False], [0.0] * 3) == 1   # hoà CER: lần không tràn khe
    assert best_index([0.4, 0.4], [False, False], [0.2, -0.05]) == 1             # rồi lần lệch ít hơn
    assert best_index([0.4, 0.4], [False, False], [0.1, 0.1]) == 0               # rồi lần trước
    assert best_index([0.6, None], [False, False], [0.0, 0.0]) == 0              # lần chưa chấm xếp sau
    assert best_index([None], [False], [0.0]) == 0


# ---- cấu hình và giám khảo ----


def test_config_defaults_and_model_path() -> None:
    cfg = VerifyConfig.from_cfg({}, {"models_dir": "/data/models"})
    assert cfg.enabled is False
    cfg = VerifyConfig.from_cfg({"verify": {"enabled": True, "judge": "phowhisper_large"}},
                                {"models_dir": "/data/models"})
    assert cfg.model_path == "/data/models/PhoWhisper-large" and cfg.device == "auto"
    cfg = VerifyConfig.from_cfg({"verify": {"enabled": True, "judge": "mock", "params": {"fail_rate": 0.5}}})
    assert cfg.model_path is None and dict(cfg.params) == {"fail_rate": 0.5}
    for bad in ({"judge": "whisper_tiny"}, {"max_cer": 0}, {"max_attempts": 0}, {"device": "tpu"},
                {"threshold": 0.3}):
        with pytest.raises(AdapterError) as ei:
            VerifyConfig.from_cfg({"verify": {"enabled": True, **bad}})
        assert ei.value.code == "INVALID_ADAPTER_PARAMS"


def test_pipeline_profiles(pipeline_cfg: dict[str, Any]) -> None:
    """gpu12: PhoWhisper-small, thiết bị auto; gpu24: PhoWhisper-large; cpu_debug: CPU; dev: giám khảo giả."""
    def cfg_of(profile: str) -> VerifyConfig:
        st = resolve_stage(pipeline_cfg, "tts", profile)
        return VerifyConfig.from_cfg(st, pipeline_cfg["paths"])

    gpu12, gpu24, cpu, dev = (cfg_of(p) for p in ("gpu12", "gpu24", "cpu_debug", "dev"))
    assert gpu12.enabled and gpu12.judge == "phowhisper_small" and gpu12.device == "auto"
    assert gpu12.model_path == "/data/models/PhoWhisper-small" and gpu12.max_attempts == 3
    assert (gpu12.max_cer, gpu12.min_errors) == (0.35, 3)
    assert gpu24.judge == "phowhisper_large" and gpu24.model_path == "/data/models/PhoWhisper-large"
    assert cpu.device == "cpu" and cpu.judge == "phowhisper_small"
    assert dev.judge == "mock" and dev.params == {"fail_rate": 0.0}
    st = resolve_stage(pipeline_cfg, "tts", "gpu12", preset="f5tts_vi")   # preset giữ khối verify
    assert VerifyConfig.from_cfg(st).judge == "phowhisper_small"


def test_mock_judge_is_deterministic(tmp_path: Path) -> None:
    a, b = tmp_path / "a.wav", tmp_path / "b.wav"
    a.write_bytes(b"RIFF-a")
    b.write_bytes(b"RIFF-b")
    items = [JudgeItem(a, "Sao giờ anh mới tới?"), JudgeItem(b, "Đi thôi!")]
    judge = MockJudge()
    with pytest.raises(AdapterError):
        judge.transcribe(items)
    judge.load()
    assert judge.transcribe(items) == ["Sao giờ anh mới tới?", "Đi thôi!"]
    judge = MockJudge(fail_rate=1.0)
    judge.load()
    out = judge.transcribe(items)
    assert out == [garble("Sao giờ anh mới tới?"), garble("Đi thôi!")] and judge.calls == [2]
    assert all(score(it.text, h).cer > 0.5 for it, h in zip(items, out))
    half = MockJudge(fail_rate=0.5)
    assert half.fails(a) == half.fails(a)


class BrokenJudge:
    name = "broken"
    device = "cpu"

    def __init__(self, where: str) -> None:
        self.where = where
        self.unloaded = False

    def load(self) -> None:
        if self.where == "load":
            raise ImportError("No module named 'transformers'")

    def transcribe(self, items: Sequence[JudgeItem]) -> list[str]:
        raise RuntimeError("CUDA error: device-side assert triggered")

    def unload(self) -> None:
        self.unloaded = True


def test_judge_failures_disable_verification(tmp_path: Path) -> None:
    cfg = VerifyConfig(enabled=True, judge="mock")
    v = Verifier(cfg, BrokenJudge("load"))
    v.load()
    assert not v.active and "transformers" in (v.error or "")
    assert v.check([(tmp_path / "a.wav", "Đi thôi!")]) is None
    assert v.metrics()["verify_error"].startswith("ImportError")
    judge = BrokenJudge("transcribe")
    v = Verifier(cfg, judge)
    v.load()
    assert v.active
    assert v.check([(tmp_path / "a.wav", "Đi thôi!")]) is None
    assert not v.active and judge.unloaded and "CUDA error" in (v.error or "")
    assert Verifier(VerifyConfig()).metrics() == {"verify_enabled": False}


# ---- khâu tts ----


class ScriptedJudge:
    """Giám khảo giả theo kịch bản: plan[lời Việt] = danh sách lần chấm "đọc sai" (True), đúng (False) hay
    chính bản chép (chuỗi); hết kịch bản thì theo fail_all."""

    name = "scripted"
    device = "cpu"

    def __init__(self, plan: dict[str, list[bool | str]] | None = None, fail_all: bool = False) -> None:
        self.plan = {k: list(v) for k, v in (plan or {}).items()}
        self.fail_all = fail_all
        self.calls: list[int] = []
        self.loads = 0

    def load(self) -> None:
        self.loads += 1

    def unload(self) -> None: ...

    def transcribe(self, items: Sequence[JudgeItem]) -> list[str]:
        self.calls.append(len(items))
        out = []
        for it in items:
            queue = self.plan.get(it.text)
            bad = queue.pop(0) if queue else self.fail_all
            out.append(bad if isinstance(bad, str) else garble(it.text) if bad else it.text)
        return out


@pytest.fixture
def data_dir(fast_tmp_path: Path) -> Path:
    return fast_tmp_path / "data"


@pytest.fixture
def judge_factory(monkeypatch: pytest.MonkeyPatch) -> Callable[..., ScriptedJudge]:
    """Thay giám khảo mà Verifier.load() dựng (create_judge) bằng ScriptedJudge."""
    def install(**kw: Any) -> ScriptedJudge:
        judge = ScriptedJudge(**kw)
        monkeypatch.setattr(verify, "create_judge", lambda cfg: judge)
        return judge

    return install


def run_stage(cfg: dict[str, Any], jd: Path, verify_over: dict[str, Any] | None = None,
              **kw: Any) -> progress.MemoryChannel:
    """Khâu tts profile dev; verify_over gộp vào stages.tts.verify."""
    st = resolve_stage(cfg, "tts", "dev", 0, None, jobfile.load(jd).get("options"))
    if verify_over is not None:
        st = {**st, "verify": {**st["verify"], **verify_over}}
    ch = progress.MemoryChannel("tts")
    progress.set_current(ch)
    try:
        tts_stage.run(jd, make_cfg(cfg, jd, data_dir=jd.parents[1], stage_over=st, **kw), ch)
    finally:
        progress.set_current(None)
    return ch


def verify_metrics(ch: progress.MemoryChannel) -> dict[str, Any]:
    return next(e for e in ch.of("metrics") if "verify_enabled" in e)


def counts(m: dict[str, Any]) -> tuple[int, int, int, int]:
    """(câu đã chấm, câu sinh lại, tổng lần sinh lại, câu vẫn lệch)."""
    return m["verify_lines"], m["verify_regenerated"], m["verify_retakes"], m["verify_mismatch"]


def test_dev_profile_verifies_every_line(data_dir: Path, pipeline_cfg: dict[str, Any], tone: Any) -> None:
    jd = make_job(data_dir, 5, tone=tone)
    ch = run_stage(pipeline_cfg, jd)
    job = jobfile.load(jd, validate=True)
    for s in job["segments"]:
        v = dict(s["tts"]["verify"])
        syllables = len(cer_text(s["vi"]).split())
        assert v.pop("syllables") == syllables and v.pop("syllable_errors") == 0
        v.pop("max_syllable_error_rate", None)
        assert v == {"ok": True, "cer": 0.0, "errors": 0, "asr_text": s["vi"], "attempts": 1, "judge": "mock",
                     "max_cer": 0.35}
        assert s["flags"]["voice_mismatch"] is False and s["tts"]["seed"] == 1234
    m = verify_metrics(ch)
    assert m["verify_judge"] == "mock" and m["verify_lines"] == 5 and m["verify_regenerated"] == 0
    assert m["verify_mismatch"] == 0 and m["verify_cer_mean"] == 0.0 and m["verify_s"] >= 0
    assert [e["message"] for e in ch.of("progress")][-1] == "Đã sinh 5/5 câu"


def test_bad_line_is_regenerated_and_best_take_kept(
    data_dir: Path, pipeline_cfg: dict[str, Any], tone: Any, judge_factory: Callable[..., ScriptedJudge]
) -> None:
    jd = make_job(data_dir, 3, tone=tone)
    judge = judge_factory(plan={"Đường kẹt xe quá, xin lỗi ông nhé.": [True, False]})
    ch = run_stage(pipeline_cfg, jd)
    assert judge.loads == 1 and judge.calls == [3, 1]       # một lô cho nhóm, một lô cho câu sinh lại
    segs = tts_of(jd)
    t2 = segs[2]["tts"]
    assert t2["seed"] == 2234 and t2["verify"]["ok"] is True and t2["verify"]["attempts"] == 2
    assert t2["verify"]["kept"] == 2 and [x["seed"] for x in t2["verify"]["tries"]] == [1234, 2234]
    assert t2["verify"]["tries"][0]["cer"] > 0.35 and segs[2]["flags"]["voice_mismatch"] is False
    assert segs[1]["tts"]["verify"]["attempts"] == 1 and "tries" not in segs[1]["tts"]["verify"]
    assert not list((jd / "tts").rglob("*.take*.wav"))
    messages = [e["message"] for e in ch.of("progress")]
    assert "Nghe lại: sinh lại 1 câu đọc chưa khớp lời" in messages and messages[-1] == "Đã sinh 3/3 câu"
    m = verify_metrics(ch)
    assert counts(m) == (3, 1, 1, 0)
    jobfile.load(jd, validate=True)
    # "Tạo lại video" (only_stale): hash theo seed của lần được giữ nên không câu nào sinh lại, verify giữ
    # nguyên
    take = (jd / "tts/2.wav").read_bytes()
    with jobfile.edit(jd) as job:
        job["run"] = {"run_no": 2, "from_stage": "tts", "only_stale": True, "keep_manual_edits": True}
    judge.calls.clear()
    ch = run_stage(pipeline_cfg, jd)
    assert [e["message"] for e in ch.of("progress")] == ["Không có câu nào cần sinh lại"]
    assert judge.calls == []
    assert (jd / "tts/2.wav").read_bytes() == take and tts_of(jd)[2]["tts"]["verify"] == t2["verify"]


def test_line_still_bad_after_all_takes_is_flagged(
    data_dir: Path, pipeline_cfg: dict[str, Any], tone: Any, judge_factory: Callable[..., ScriptedJudge]
) -> None:
    jd = make_job(data_dir, 3, tone=tone)
    judge = judge_factory(fail_all=True)
    ch = run_stage(pipeline_cfg, jd)
    assert judge.calls == [3, 3, 3]
    for s in tts_of(jd).values():
        v = s["tts"]["verify"]
        assert v["ok"] is False and v["attempts"] == 3 and len(v["tries"]) == 3 and 1 <= v["kept"] <= 3
        assert s["tts"]["seed"] == v["tries"][v["kept"] - 1]["seed"]
        assert s["flags"]["voice_mismatch"] is True and (jd / s["tts"]["audio"]).is_file()
        assert s["tts"]["verify"]["asr_text"] == garble(s["vi"])
    assert not list((jd / "tts").rglob("*.take*.wav"))
    messages = [e["message"] for e in ch.of("progress")]
    assert messages.count("Nghe lại: sinh lại 3 câu đọc chưa khớp lời") == 2
    m = verify_metrics(ch)
    assert counts(m) == (3, 3, 6, 3)
    assert m["verify_cer_mean"] > 0.35
    jobfile.load(jd, validate=True)


def test_retake_uses_fallback_ref_for_line_refs(
    data_dir: Path, pipeline_cfg: dict[str, Any], tone: Any, judge_factory: Callable[..., ScriptedJudge],
    monkeypatch: pytest.MonkeyPatch
) -> None:
    """Câu dùng mẫu theo câu (clone_per_line): lần sinh lại thứ hai dùng mẫu nhân vật đã làm sạch (mẫu dự
    phòng), lần thứ ba quay lại mẫu theo câu với seed mới."""
    jd = make_job(data_dir, 2, tone=tone, modes={"SPK_0": "clone", "SPK_1": "clone_per_line"})
    judge_factory(plan={"Đường kẹt xe quá, xin lỗi ông nhé.": [True, True, True]})
    seen: list[TTSRequest] = []
    real = tts_stage.DurationController.synthesize

    def spy(self: Any, req: TTSRequest, *args: Any, **kwargs: Any) -> TTSResult:
        seen.append(req)
        return real(self, req, *args, **kwargs)

    monkeypatch.setattr(tts_stage.DurationController, "synthesize", spy)
    run_stage(pipeline_cfg, jd)
    line2 = [r for r in seen if r.out_path.name == "2.wav"]
    assert [r.seed for r in line2] == [1234, 2234, 3234]
    assert line2[0].ref is not None and line2[0].ref.wav_path == jd / "refs" / "lines" / "2.cond.wav"
    assert line2[1].ref is not None and line2[1].ref.wav_path == jd / "refs" / "SPK_1.cond.wav"
    assert "retry_ref" not in line2[1].extra and "retry_ref" in line2[2].extra
    assert line2[2].ref is not None and line2[2].ref.wav_path == jd / "refs" / "lines" / "2.cond.wav"
    t2 = tts_of(jd)[2]["tts"]
    assert [x["fallback_ref"] for x in t2["verify"]["tries"]] == [False, True, False]
    if t2["verify"]["kept"] == 2:
        assert t2["meta"]["ref_file"] == "refs/SPK_1.cond.wav"


def test_judge_unavailable_keeps_stage_running(data_dir: Path, pipeline_cfg: dict[str, Any], tone: Any,
                                               fast_tmp_path: Path) -> None:
    """Giám khảo thật không nạp được (venv core không có transformers, hoặc thiếu model): khâu vẫn xong, không
    có khối verify, metrics ghi verify_error."""
    jd = make_job(data_dir, 2, tone=tone)
    ch = run_stage(pipeline_cfg, jd, verify_over={"judge": "phowhisper_small", "device": "cpu", "params": {},
                                                  "model_path": str(fast_tmp_path / "no-model")})
    for s in tts_of(jd).values():
        assert s["tts"] is not None and "verify" not in s["tts"] and s["flags"]["voice_mismatch"] is False
    m = verify_metrics(ch)
    assert m["verify_lines"] == 0 and m["verify_error"]


def test_regenerated_line_clears_old_mismatch(data_dir: Path, pipeline_cfg: dict[str, Any],
                                              tone: Any) -> None:
    jd = make_job(data_dir, 2, tone=tone)
    with jobfile.edit(jd) as job:
        job["segments"][0]["flags"] = {"voice_mismatch": True, "too_long": False}
    ch = run_stage(pipeline_cfg, jd, verify_over={"enabled": False})
    seg = tts_of(jd)[1]
    assert seg["flags"]["voice_mismatch"] is False and "verify" not in seg["tts"]
    assert verify_metrics(ch)["verify_enabled"] is False and "verify_lines" not in verify_metrics(ch)


def test_failing_line_saves_checked_group(
    data_dir: Path, pipeline_cfg: dict[str, Any], tone: Any, judge_factory: Callable[..., ScriptedJudge]
) -> None:
    """Một câu lỗi giữa nhóm: các câu đã sinh trong nhóm được chấm (không sinh lại) và ghi, rồi báo lỗi."""
    jd = make_job(data_dir, 3, tone=tone)
    with jobfile.edit(jd) as job:
        for s in job["segments"]:
            s["speaker"] = "SPK_0"
        job["segments"][2]["vi"] = "..."
    judge = judge_factory(fail_all=True)
    with pytest.raises(StageError) as ei:
        run_stage(pipeline_cfg, jd)
    assert ei.value.details["segment_id"] == "seg_00003" and judge.calls == [2]
    segs = tts_of(jd)
    for i in (1, 2):
        assert segs[i]["tts"]["verify"]["attempts"] == 1 and segs[i]["flags"]["voice_mismatch"] is True
    assert segs[3]["tts"] is None


def test_oom_on_retake_is_raised_after_saving(
    data_dir: Path, pipeline_cfg: dict[str, Any], tone: Any, judge_factory: Callable[..., ScriptedJudge],
    monkeypatch: pytest.MonkeyPatch
) -> None:
    class OutOfMemoryError(RuntimeError):
        pass

    jd = make_job(data_dir, 2, tone=tone)
    judge_factory(fail_all=True)
    real = tts_stage.DurationController.synthesize

    def oom_on_retake(self: Any, req: TTSRequest, *args: Any, **kwargs: Any) -> TTSResult:
        if req.seed != 1234:
            raise OutOfMemoryError("CUDA out of memory")
        return real(self, req, *args, **kwargs)

    monkeypatch.setattr(tts_stage.DurationController, "synthesize", oom_on_retake)
    with pytest.raises(OutOfMemoryError):
        run_stage(pipeline_cfg, jd)
    for s in tts_of(jd).values():
        assert s["tts"]["seed"] == 1234 and s["tts"]["verify"]["attempts"] == 1
        assert s["flags"]["voice_mismatch"] is True and (jd / s["tts"]["audio"]).is_file()


# ---- synthesize ----


def test_synthesize_task_verifies_and_reports(
    data_dir: Path, pipeline_cfg: dict[str, Any], tone: Any, judge_factory: Callable[..., ScriptedJudge]
) -> None:
    jd = make_job(data_dir, 3, tone=tone)
    with jobfile.edit(jd) as job:
        job["task_params"] = {"seg_00001": {"task_id": "task_k2p9x4mz", "seed": 42, "duration_mode": 2,
                                            "target_duration": 2.68}}
    judge = judge_factory(plan={"Sao giờ anh mới tới?": [True, False]})
    ch = progress.MemoryChannel("tts")
    progress.set_current(ch)
    try:
        cfg = make_cfg(pipeline_cfg, jd, "synthesize", data_dir=data_dir)
        out = tts_stage.run_task("synthesize", jd, cfg, ["seg_00001"], ch)
    finally:
        progress.set_current(None)
    assert out.done == ["seg_00001"] and judge.calls == [1, 1]
    done = ch.of("segment_done")[0]
    assert done["seed"] == 1042 and done["voice_mismatch"] is False
    assert done["verify"] == {"ok": True, "cer": 0.0, "attempts": 2}
    t1 = tts_of(jd)[1]["tts"]
    assert t1["seed"] == 1042 and t1["verify"]["kept"] == 2
    assert verify_metrics(ch)["verify_regenerated"] == 1
    take = (jd / "tts/1.wav").read_bytes()
    judge.calls.clear()
    ch = run_stage(pipeline_cfg, jd)        # lượt 1: câu 1 đã có giọng (seed 1042 "dính"), chỉ sinh câu 2, 3
    assert [e["message"] for e in ch.of("progress")][-1] == "Đã sinh 2/2 câu" and judge.calls == [2]
    assert (jd / "tts/1.wav").read_bytes() == take and tts_of(jd)[1]["tts"]["seed"] == 1042
    jobfile.load(jd, validate=True)


# ---- giám khảo thật (venv TTS, CPU) ----

_REAL = r"""
import json, sys, time
from pathlib import Path
import numpy as np, soundfile as sf
from dubcore.core import registry
from dubcore.core.interfaces import TTSRequest
from dubcore.tts.verify import Verifier, VerifyConfig
p, out = json.loads(sys.argv[1]), Path(sys.argv[2])
text = "Tôi chưa từng nói cô ấy lấy tiền của tôi."
if p.get("mms"):
    tts = registry.create("tts", "mms_tts_vie", {"model": p["mms"], "device": "cpu", "cpu_threads": 4})
    tts.load()
    tts.synthesize(TTSRequest(text=text, out_path=out / "a.wav", seed=1234))
    tts.unload()
    wav, sr = sf.read(str(out / "a.wav"), dtype="float32")
    sf.write(str(out / "rev.wav"), wav[::-1].copy(), sr)
v = Verifier(VerifyConfig(enabled=True, judge="phowhisper_small", model_path=p["judge"], device="cpu",
                          cpu_threads=4))
t0 = time.monotonic()
v.load()
load_s = time.monotonic() - t0
checks = v.check([(out / "a.wav", text), (out / "rev.wav", text)])
v.unload()
rows = [{"cer": c.cer, "asr": c.asr_text, "passed": v.passed(c)} for c in checks or []]
print(json.dumps({"error": v.error, "load_s": load_s, "device": v.judge.device if v.judge else None,
                  "checks": rows}))
"""


@pytest.mark.model
@pytest.mark.timeout(900)
def test_real_phowhisper_judge(require_venv: Callable[[str], Path], require_model: Callable[[str], Path],
                               tmp_path: Path) -> None:
    """Câu MMS (venv llm) được PhoWhisper-small chép đúng (CER thấp, qua ngưỡng); bản đảo ngược (âm vô
    nghĩa) bị bắt; chấm lại trong venv indextts (venv TTS mặc định, transformers 4.52) cho cùng kết luận."""
    llm = require_venv("llm")
    mms, judge = require_model("mms-tts-vie"), require_model("PhoWhisper-small")
    env = {**os.environ, "CUDA_VISIBLE_DEVICES": "", "HF_HUB_OFFLINE": "1", "OMP_NUM_THREADS": "4"}

    def run(python: Path, params: dict[str, Any]) -> dict[str, Any]:
        proc = subprocess.run([str(python), "-c", _REAL, json.dumps(params), str(tmp_path)],
                              capture_output=True, text=True, env=env, timeout=840, check=False)
        assert proc.returncode == 0, proc.stderr[-3000:]
        return json.loads(proc.stdout.strip().splitlines()[-1])

    res = run(llm, {"mms": str(mms), "judge": str(judge)})
    assert res["error"] is None and res["device"] == "cpu"
    good, rev = res["checks"]
    assert good["passed"] and good["cer"] < 0.3, good
    assert not rev["passed"] and rev["cer"] > 0.5, rev
    indextts = Path(str(llm).replace("/llm/", "/indextts/"))
    if indextts.is_file():
        res2 = run(indextts, {"judge": str(judge)})
        assert res2["error"] is None and [c["passed"] for c in res2["checks"]] == [True, False]


# ---- theo âm tiết (docs/adr/1027) ----


def test_score_counts_wrong_syllables_including_tone() -> None:
    c = score("Dạ.", "dợ")
    assert (c.syllable_errors, c.syllables, c.errors) == (1, 1, 1)
    c = score("Tần Vương có ý gì?", "thằng phương có ý gì")
    assert (c.syllable_errors, c.syllables) == (2, 5)
    c = score("Hoà bình", "hòa bình")                     # khác kiểu viết không phải lỗi
    assert c.syllable_errors == 0 and c.cer == 0.0
    assert score("Ăn đi", "ăn đi ăn đi ăn").syllable_errors == 3   # thừa chữ (ảo giác) cũng là lỗi


def test_syllable_rule_retakes_short_lines_the_char_rule_lets_through() -> None:
    from dubcore.tts.verify import allowed_syllable_errors

    old = Verifier(VerifyConfig(enabled=True, judge="mock"))
    new = Verifier(VerifyConfig(enabled=True, judge="mock", max_syllable_error_rate=0.1))
    short = score("Nói.", "rồi")                          # 2 ký tự sai: luật cũ cho qua
    assert not old.needs_retake(short) and new.needs_retake(short)
    assert old.passed(short) and new.passed(short)          # cờ voice_mismatch vẫn theo CER: không gắn cờ
    half = score("Anh đi đi, tôi không cần!", "anh đi đi tới công trình")   # 3/6 âm tiết sai, CER 0,30
    assert new.needs_retake(half) and not old.needs_retake(half)
    wrong = score("Đổi món trưa không?", "độ mẫn chưa khỏi")                # CER 0,44: lệch rõ, gắn cờ
    assert new.needs_retake(wrong) and old.needs_retake(wrong) and not new.passed(wrong)
    assert allowed_syllable_errors(9, 0.1) == 0 and allowed_syllable_errors(10, 0.1) == 1
    long = score("Ta biết ngay ngươi là người Hà Đông mà, ngươi thử đoán xem",
                 "ta biết ngay người là người hà đông mà ngươi thử đoán xem")
    assert long.syllables == 13 and long.syllable_errors == 1 and not new.needs_retake(long)
    with pytest.raises(AdapterError):
        VerifyConfig(enabled=True, judge="mock", max_syllable_error_rate=1.5)


def test_best_index_prefers_fewer_wrong_syllables() -> None:
    # lần 1 CER thấp hơn nhưng sai 2 âm tiết (dấu thanh), lần 2 sai 1 âm tiết
    assert best_index([0.10, 0.20], [False, False], [0.0, 0.0]) == 0
    assert best_index([0.10, 0.20], [False, False], [0.0, 0.0], [2, 1]) == 1
    assert best_index([0.10, None], [False, False], [0.0, 0.0], [1, None]) == 0


@pytest.mark.parametrize("rate", [None, 0.15])
def test_wrong_syllables_trigger_retake_only_with_syllable_rule(
    data_dir: Path, pipeline_cfg: dict[str, Any], tone: Any, judge_factory: Callable[..., ScriptedJudge],
    rate: float | None
) -> None:
    """Lần 1 đọc sai 2/8 âm tiết ("quá" thành "qua", "nhé" thành "nhá"): CER chỉ 0,06 nên luật CER cho qua;
    luật âm tiết 15 % (cho sai tối đa 1 âm tiết) sinh lại và giữ lần đúng. Cờ voice_mismatch không gắn ở cả
    hai."""
    jd = make_job(data_dir, 3, tone=tone)
    line = "Đường kẹt xe quá, xin lỗi ông nhé."
    judge_factory(plan={line: ["đường kẹt xe qua xin lỗi ông nhá", False]})
    ch = run_stage(pipeline_cfg, jd, verify_over={"max_syllable_error_rate": rate})
    v = tts_of(jd)[2]["tts"]["verify"]
    if rate is None:
        assert v["attempts"] == 1 and v["syllable_errors"] == 2 and v["ok"] is True
        assert "max_syllable_error_rate" not in v
    else:
        assert v["attempts"] == 2 and v["kept"] == 2 and v["syllable_errors"] == 0 and v["ok"] is True
        assert [t["syllable_errors"] for t in v["tries"]] == [2, 0] and v["max_syllable_error_rate"] == 0.15
    assert v["syllables"] == 8 and tts_of(jd)[2]["flags"]["voice_mismatch"] is False
    m = verify_metrics(ch)
    assert m["verify_syllable_error_rate"] == (round(2 / m_syllables(jd), 4) if rate is None else 0.0)
    jobfile.load(jd, validate=True)


def m_syllables(jd: Path) -> int:
    return sum(s["tts"]["verify"]["syllables"] for s in tts_of(jd).values())


def test_retake_changes_cycle_and_validation() -> None:
    from dubcore.tts.verify import retake_changes

    cfg = VerifyConfig.from_cfg({"verify": {"enabled": True, "judge": "mock",
                                            "retakes": [{"emotion_alpha": 0.35}, {"temperature": 0.5}]}})
    assert cfg.retakes == ({"emotion_alpha": 0.35}, {"temperature": 0.5})
    assert [retake_changes(cfg, a) for a in (1, 2, 3, 4)] == [
        {}, {"emotion_alpha": 0.35}, {"temperature": 0.5}, {"emotion_alpha": 0.35}]
    assert retake_changes(VerifyConfig(enabled=True, judge="mock"), 2) == {}
    bads = ([{"temperature": 0}], [{"emotion_alpha": 1.5}], [{"top_p": 0.5}], [{"temperature": True}], ["x"])
    for bad in bads:
        with pytest.raises(AdapterError):
            VerifyConfig.from_cfg({"verify": {"enabled": True, "judge": "mock", "retakes": bad}})


def test_retakes_change_sampling_and_are_recorded(
    data_dir: Path, pipeline_cfg: dict[str, Any], tone: Any, judge_factory: Callable[..., ScriptedJudge],
    monkeypatch: pytest.MonkeyPatch
) -> None:
    """Lần 2 theo cảm xúc nhẹ hơn (adapter giả không có mẫu cảm xúc: không đổi gì), lần 3 hạ nhiệt độ: lần giữ
    ghi seg.tts.retake, mọi lần ghi tries[].changes (docs/adr/1027)."""
    from dubcore.core.interfaces import GENERATION_KEY
    from dubcore.tts.duration import DurationController

    seen: list[Any] = []
    orig = DurationController.synthesize

    def record(self: Any, req: Any, *a: Any, **kw: Any) -> Any:
        seen.append((req.text, req.seed, (req.extra or {}).get(GENERATION_KEY)))
        return orig(self, req, *a, **kw)

    monkeypatch.setattr(DurationController, "synthesize", record)
    jd = make_job(data_dir, 3, tone=tone)
    line = "Đường kẹt xe quá, xin lỗi ông nhé."
    judge_factory(plan={line: [True, True, False]})
    run_stage(pipeline_cfg, jd, verify_over={"max_syllable_error_rate": 0.15,
                                             "retakes": [{"emotion_alpha": 0.35}, {"temperature": 0.5}]})
    mine = [(seed, gen) for text, seed, gen in seen if "kẹt xe" in text]
    assert mine == [(1234, None), (2234, None), (3234, {"temperature": 0.5})]
    t = tts_of(jd)[2]["tts"]
    assert t["seed"] == 3234 and t["retake"] == {"temperature": 0.5} and t["verify"]["kept"] == 3
    changes = [x.get("changes") for x in t["verify"]["tries"]]
    assert changes == [None, {"emotion_alpha": 0.35}, {"temperature": 0.5}]
    assert "retake" not in tts_of(jd)[1]["tts"]
    jobfile.load(jd, validate=True)
