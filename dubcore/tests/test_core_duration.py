"""DurationController với adapter TTS giả: mọi chiến lược, ngân sách tăng tốc, too_long, meta.

Phần đầu dùng hàm đo/Stretcher giả để có số chính xác như phần "Đã chạy thử" của code khung (độ dài
câu mã hoá bằng số mẫu ở 1 kHz). Phần cuối chạy với speech_span, trim_silence và Stretcher thật (ffmpeg).
"""

from __future__ import annotations

import os
import random
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import soundfile as sf

from dubcore.core.audio_utils import speech_span
from dubcore.core.interfaces import AdapterError, Stage, TTSCapabilities, TTSRequest, TTSResult, VoiceRef
from dubcore.core.interfaces import DurationControl as DC
from dubcore.tts.duration import (
    DurationController,
    DurationPolicy,
    Strategy,
    Stretcher,
    duration_factor_range,
    policy_from_options,
    supported_duration_modes,
)

SR = 1000


def _write_len(path: Path, seconds: float, sr: int = SR) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(path), np.full(max(1, int(round(seconds * sr))), 0.1, np.float32), sr, subtype="PCM_16")


def _file_seconds(path: Path) -> float:
    info = sf.info(str(path))
    return info.frames / info.samplerate


class FakeTTS:
    """Adapter giả: câu tự nhiên dài `natural` giây; SPEED chia theo tốc độ; TOTAL_DURATION (và TOKENS không
    có natural_estimate) ra đúng target_duration × (1 + native_error). TOKENS có extra natural_estimate (chế
    độ vừa khe, docs/adr/0996) như IndexTTS: câu ngắn hơn khe giữ độ dài tự nhiên, dài hơn thì nén phần vượt
    (tối đa max_compress) và báo meta.s2m_speedup; `capped` là danh sách cờ chạm trần cho từng lần gọi
    TOKENS."""

    name = "fake_tts"
    stage = Stage.TTS

    def __init__(
        self,
        natural: float,
        controls: set[DC],
        speed_range: tuple[float, float] | None = (0.7, 1.5),
        duration_embedding: bool = False,
        native_error: float = 0.0,
        sr: int = SR,
        capped: list[bool] | None = None,
        max_compress: float = 1.3,
    ) -> None:
        self.capabilities = TTSCapabilities(
            languages=frozenset({"vi"}),
            sample_rate=sr,
            license="test",
            duration_controls=frozenset(controls | {DC.NONE}),
            speed_range=speed_range if DC.SPEED in controls else None,
            duration_embedding=duration_embedding,
        )
        self.natural = natural
        self.native_error = native_error
        self.sr = sr
        self.capped = list(capped or [])
        self.max_compress = max_compress
        self.requests: list[TTSRequest] = []

    def load(self) -> None:
        pass

    def unload(self) -> None:
        pass

    def synthesize(self, req: TTSRequest) -> TTSResult:
        self.requests.append(req)
        meta: dict[str, Any] = {}
        if req.control is DC.SPEED:
            dur = self.natural / req.speed
        elif req.control is DC.TOKENS and "natural_estimate" in req.extra:
            assert req.target_duration is not None
            fit = min(self.natural, max(req.target_duration, self.natural / self.max_compress))
            dur = fit * (1.0 + self.native_error)
            meta = {"s2m_speedup": round(self.natural / fit, 4),
                    "capped": self.capped.pop(0) if self.capped else False}
        elif req.control in (DC.TOTAL_DURATION, DC.TOKENS):
            assert req.target_duration is not None
            dur = req.target_duration * (1.0 + self.native_error)
        else:
            dur = self.natural
        _write_len(req.out_path, dur, self.sr)
        return TTSResult(
            wav_path=req.out_path,
            duration=dur,
            sample_rate=self.sr,
            control=req.control,
            speed=req.speed if req.control is DC.SPEED else 1.0,
            target_duration=req.target_duration,
            seed=req.seed,
            meta=meta,
        )


class FakeStretcher:
    def __init__(self) -> None:
        self.calls: list[float] = []

    def stretch(self, src: Path, dst: Path, tempo: float) -> None:
        self.calls.append(tempo)
        _write_len(dst, _file_seconds(src) / tempo, sf.info(str(src)).samplerate)


def make_ctrl(
    adapter: FakeTTS, natural_estimate: float | None = None, policy: DurationPolicy | None = None
) -> tuple[DurationController, FakeStretcher]:
    st = FakeStretcher()
    est = natural_estimate if natural_estimate is not None else adapter.natural
    ctrl = DurationController(
        adapter,
        policy,
        stretcher=st,
        measure=_file_seconds,
        trim=lambda p: None,  # type: ignore[arg-type]
        estimate=lambda text: est,
    )
    return ctrl, st


def req(tmp_path: Path, text: str = "Sao giờ anh mới tới?") -> TTSRequest:
    return TTSRequest(
        text=text,
        out_path=tmp_path / "tts" / "12.wav",
        seed=1234,
        ref=VoiceRef(tmp_path / "refs" / "SPK_0.wav", text="你怎么现在才来？", lang="zh"),
    )


# ---- Mức 1: regenerate ----


def test_level1_converges_in_two_attempts(tmp_path: Path) -> None:
    ad = FakeTTS(3.0, {DC.SPEED})
    ctrl, st = make_ctrl(ad)
    res = ctrl.synthesize(req(tmp_path), target=2.7, duration_mode=1)
    assert res.strategy == "regenerate" and res.attempts == 2
    assert res.speed == pytest.approx(1.111, abs=1e-3)
    assert res.meta["total_speedup"] == pytest.approx(1.111, abs=1e-3)
    assert res.meta["too_long"] is False
    assert abs(res.meta["fit_error"]) <= 0.01
    assert not st.calls
    assert res.wav_path == tmp_path / "tts" / "12.wav" and res.wav_path.exists()
    assert _file_seconds(res.wav_path) == pytest.approx(2.7, abs=0.002)
    assert list((tmp_path / "tts" / "tmp").iterdir()) == []  # file thử của mức 1 đã dọn
    assert [r.control for r in ad.requests] == [DC.SPEED, DC.SPEED]
    assert ad.requests[1].out_path == tmp_path / "tts" / "tmp" / "12.try2.wav"


def test_level1_hits_speed_ceiling_then_too_long(tmp_path: Path) -> None:
    ctrl, st = make_ctrl(FakeTTS(5.0, {DC.SPEED}))
    res = ctrl.synthesize(req(tmp_path), target=2.7, duration_mode=1)
    assert res.speed == pytest.approx(1.3)
    assert not st.calls  # hết ngân sách: không post_stretch thêm
    assert res.meta["total_speedup"] == pytest.approx(1.3)
    assert res.meta["too_long"] is True
    assert res.duration == pytest.approx(5.0 / 1.3, abs=0.002)


def test_level1_never_slows_down_short_lines(tmp_path: Path) -> None:
    ad = FakeTTS(2.0, {DC.SPEED})
    ctrl, st = make_ctrl(ad)
    res = ctrl.synthesize(req(tmp_path), target=2.7, duration_mode=1)
    assert res.attempts == 1 and res.speed == 1.0
    assert res.meta["too_long"] is False and res.meta["fit_error"] < 0
    assert res.meta["total_speedup"] == 1.0 and not st.calls


def test_level1_without_speed_uses_post_stretch_within_budget(tmp_path: Path) -> None:
    ctrl, st = make_ctrl(FakeTTS(3.0, set()))
    res = ctrl.synthesize(req(tmp_path), target=2.7, duration_mode=1)
    assert res.strategy == "post_stretch"
    assert st.calls == [pytest.approx(3.0 / 2.7, abs=1e-4)]
    assert res.meta["stretch"] == pytest.approx(1.1111, abs=1e-4)
    assert res.duration == pytest.approx(2.7, abs=0.002) and res.meta["too_long"] is False
    ctrl, st = make_ctrl(FakeTTS(5.0, set()))
    res = ctrl.synthesize(req(tmp_path), target=2.7, duration_mode=1)
    assert st.calls == [pytest.approx(1.3)]
    assert res.meta["total_speedup"] == pytest.approx(1.3) and res.meta["too_long"] is True


# ---- Mức 2 và 3: native ----


@pytest.mark.parametrize(("natural", "expected_target"), [(3.5, 2.7), (5.0, 3.846), (2.0, 2.0)])
def test_native_target_respects_budget(tmp_path: Path, natural: float, expected_target: float) -> None:
    ad = FakeTTS(natural, {DC.TOTAL_DURATION, DC.SPEED})
    ctrl, st = make_ctrl(ad, natural_estimate=natural)
    res = ctrl.synthesize(req(tmp_path), target=2.7, duration_mode=2)
    assert res.strategy == "native"
    assert res.meta["native_target"] == pytest.approx(expected_target, abs=1e-3)
    assert ad.requests[0].control is DC.TOTAL_DURATION
    assert ad.requests[0].target_duration == pytest.approx(expected_target, abs=1e-3)
    assert res.meta["implied_speed"] == pytest.approx(max(1.0, natural / expected_target), abs=1e-3)
    assert res.meta["total_speedup"] <= 1.3 + 1e-9
    assert not st.calls
    assert res.meta["too_long"] is (natural == 5.0)


def test_native_uses_tokens_and_post_stretch_for_residual(tmp_path: Path) -> None:
    ad = FakeTTS(3.0, {DC.TOKENS}, native_error=0.10)  # model ra dài hơn núm 10 %
    ctrl, st = make_ctrl(ad, natural_estimate=3.0)
    res = ctrl.synthesize(req(tmp_path), target=2.7, duration_mode=2)
    assert ad.requests[0].control is DC.TOKENS
    implied = 3.0 / 2.7                                   # S2M đã nén 1,111 lần (meta.s2m_speedup)
    assert res.meta["implied_speed"] == pytest.approx(implied, abs=1e-3)
    assert st.calls == [pytest.approx(min(1.1, 1.3 / implied), abs=1e-3)]
    assert res.meta["total_speedup"] == pytest.approx(implied * 1.1, abs=2e-3)
    assert res.meta["total_speedup"] <= 1.3 + 1e-9


@pytest.mark.parametrize(("natural", "estimate", "slot", "duration", "s2m", "too_long"), [
    (3.0, 2.2, 4.0, 3.0, 1.0, False),     # ước lượng thấp, khe đủ: nói hết ở độ dài tự nhiên, không nén
    (2.0, 3.5, 6.0, 2.0, 1.0, False),     # ước lượng cao: vẫn dừng tự nhiên, không kéo cho đầy khe
    (3.3, 2.0, 3.0, 3.0, 1.1, False),     # dài hơn khe 10 %: nén đúng phần vượt
    (5.0, 3.0, 3.0, 5.0 / 1.3, 1.3, True),  # cần nén 1,67 lần: S2M 1,3, hết ngân sách, không post_stretch
])
def test_native_tokens_sends_slot_and_estimate(tmp_path: Path, natural: float, estimate: float, slot: float,
                                               duration: float, s2m: float, too_long: bool) -> None:
    """TOKENS (docs/adr/0996): adapter nhận KHE làm target_duration và ước lượng trong extra natural_estimate;
    implied_speed là mức nén S2M thật nên post_stretch và atempo của mix chỉ dùng phần ngân sách còn lại."""
    ad = FakeTTS(natural, {DC.TOKENS})
    ctrl, st = make_ctrl(ad, natural_estimate=estimate)
    res = ctrl.synthesize(req(tmp_path), target=slot, duration_mode=2)
    sent = ad.requests[0]
    assert sent.control is DC.TOKENS and sent.target_duration == slot
    assert sent.extra["natural_estimate"] == pytest.approx(estimate)
    assert res.duration == pytest.approx(duration, abs=0.002)
    assert res.meta["implied_speed"] == pytest.approx(s2m, abs=1e-3)
    assert res.meta["total_speedup"] == pytest.approx(s2m, abs=1e-3) and not st.calls
    assert res.meta["native_target"] == slot and res.meta["natural_estimate"] == pytest.approx(estimate)
    assert res.meta["too_long"] is too_long and res.attempts == 1 and "retried" not in res.meta


def test_capped_line_is_retried_once_with_new_seed(tmp_path: Path) -> None:
    from dubcore.core.interfaces import VoiceRef as VR

    alt = VR(tmp_path / "refs" / "SPK_0.cond.wav", lang="en")
    ad = FakeTTS(2.0, {DC.TOKENS}, capped=[True, False])
    ctrl, _ = make_ctrl(ad, natural_estimate=2.0)
    r = req(tmp_path)
    r.extra["retry_ref"] = alt
    res = ctrl.synthesize(r, target=3.0, duration_mode=2)
    first, second = ad.requests
    assert "retry_ref" not in first.extra and "retry_ref" not in second.extra   # không gửi xuống adapter
    assert (first.seed, second.seed) == (1234, 1235) and first.ref is r.ref and second.ref is alt
    assert second.out_path == tmp_path / "tts" / "tmp" / "12.retry.wav"
    assert res.attempts == 2 and res.meta["retried"] is True and res.meta["capped"] is False
    assert res.meta["retry_ref_used"] is True and res.meta["seed_used"] == 1235 and res.meta["first_capped"]
    assert res.wav_path == tmp_path / "tts" / "12.wav" and res.wav_path.exists()
    assert list((tmp_path / "tts" / "tmp").iterdir()) == []


def test_capped_twice_keeps_first_attempt(tmp_path: Path) -> None:
    ad = FakeTTS(2.0, {DC.TOKENS}, capped=[True, True])
    ctrl, _ = make_ctrl(ad, natural_estimate=2.0)
    res = ctrl.synthesize(req(tmp_path), target=3.0, duration_mode=2)
    assert len(ad.requests) == 2 and ad.requests[1].ref is ad.requests[0].ref   # không có mẫu dự phòng
    assert res.attempts == 2 and res.meta["capped"] is True and res.meta["retry_capped"] is True
    assert res.wav_path == tmp_path / "tts" / "12.wav" and list((tmp_path / "tts" / "tmp").iterdir()) == []


def test_retry_error_keeps_first_but_oom_propagates(tmp_path: Path) -> None:
    class Failing(FakeTTS):
        def __init__(self, exc: BaseException) -> None:
            super().__init__(2.0, {DC.TOKENS}, capped=[True])
            self.exc = exc

        def synthesize(self, req: TTSRequest) -> TTSResult:
            if self.requests:
                self.requests.append(req)
                raise self.exc
            return super().synthesize(req)

    ctrl, _ = make_ctrl(Failing(AdapterError("EMPTY_AUDIO", "x")), natural_estimate=2.0)
    res = ctrl.synthesize(req(tmp_path), target=3.0, duration_mode=2)
    assert res.meta["capped"] is True and res.meta["retried"] is True and res.meta["retry_capped"] is None

    class OutOfMemoryError(RuntimeError):
        pass

    ctrl, _ = make_ctrl(Failing(OutOfMemoryError("CUDA out of memory")), natural_estimate=2.0)
    with pytest.raises(OutOfMemoryError):
        ctrl.synthesize(req(tmp_path), target=3.0, duration_mode=2)


def test_level3_uses_embedding_only_when_available(tmp_path: Path) -> None:
    ad = FakeTTS(3.0, {DC.TOKENS}, duration_embedding=True)
    ctrl, _ = make_ctrl(ad)
    ctrl.synthesize(req(tmp_path), target=3.0, duration_mode=3)
    assert ad.requests[0].use_duration_embedding is True
    ad2 = FakeTTS(3.0, {DC.TOTAL_DURATION})
    ctrl2, _ = make_ctrl(ad2)
    res = ctrl2.synthesize(req(tmp_path), target=3.0, duration_mode=3)  # tự hạ về mức 2
    assert res.strategy == "native" and ad2.requests[0].use_duration_embedding is False
    ad3 = FakeTTS(3.0, {DC.SPEED})
    ctrl3, _ = make_ctrl(ad3)
    assert ctrl3.synthesize(req(tmp_path), target=3.0, duration_mode=3).strategy == "regenerate"


def test_choose_table(tmp_path: Path) -> None:
    speed_native = DurationController(FakeTTS(1, {DC.SPEED, DC.TOTAL_DURATION}), stretcher=FakeStretcher())  # type: ignore[arg-type]
    assert speed_native.choose(1) is Strategy.REGENERATE
    assert speed_native.choose(2) is Strategy.NATIVE
    assert speed_native.choose(3) is Strategy.NATIVE
    none_only = DurationController(FakeTTS(1, set()), stretcher=FakeStretcher())  # type: ignore[arg-type]
    assert none_only.choose(1) is Strategy.POST_STRETCH and none_only.choose(2) is Strategy.POST_STRETCH
    with pytest.raises(AdapterError) as ei:
        none_only.choose(1, Strategy.REGENERATE)
    assert ei.value.code == "DURATION_STRATEGY_UNSUPPORTED"
    with pytest.raises(AdapterError):
        none_only.choose(2, Strategy.NATIVE)
    assert none_only.choose(2, Strategy.NONE) is Strategy.NONE


def test_override_none_generates_naturally(tmp_path: Path) -> None:
    ctrl, st = make_ctrl(FakeTTS(4.0, {DC.SPEED}))
    res = ctrl.synthesize(req(tmp_path), target=2.7, override=Strategy.NONE)
    assert res.strategy == "none" and not st.calls and res.meta["too_long"] is True


# ---- duration_factor (mức 1, người dùng đặt) ----


def test_duration_factor_sets_speed(tmp_path: Path) -> None:
    ad = FakeTTS(3.0, {DC.SPEED}, speed_range=(0.7, 1.5))
    ctrl, st = make_ctrl(ad)
    res = ctrl.synthesize(req(tmp_path), target=2.7, duration_factor=1.25)
    assert res.speed == pytest.approx(0.8) and res.meta["duration_factor"] == 1.25
    assert res.strategy == "regenerate" and len(ad.requests) == 1 and not st.calls
    res = ctrl.synthesize(req(tmp_path), target=2.7, duration_factor=0.5)
    assert res.speed == pytest.approx(1.3)  # kẹp ngân sách
    assert res.meta["total_speedup"] == pytest.approx(1.3)
    with pytest.raises(AdapterError) as ei:
        ctrl.synthesize(req(tmp_path), target=2.7, duration_factor=3.0)
    assert ei.value.code == "INVALID_DURATION_FACTOR"


def test_duration_factor_without_speed_uses_stretch(tmp_path: Path) -> None:
    ctrl, st = make_ctrl(FakeTTS(2.0, set()))
    res = ctrl.synthesize(req(tmp_path), target=2.7, duration_factor=1.25)
    assert res.strategy == "post_stretch"
    assert st.calls == [pytest.approx(0.8)]
    assert res.meta["stretch"] == pytest.approx(0.8)
    assert res.duration == pytest.approx(2.5, abs=0.002)


# ---- target sai, nghe thử ----


def test_invalid_target(tmp_path: Path) -> None:
    ctrl, _ = make_ctrl(FakeTTS(2.0, {DC.SPEED}))
    for bad in (0.0, -1.0):
        with pytest.raises(AdapterError) as ei:
            ctrl.synthesize(req(tmp_path), target=bad)
        assert ei.value.code == "INVALID_TARGET_DURATION"


def test_preview_without_target_is_strategy_none(tmp_path: Path) -> None:
    ad = FakeTTS(4.0, {DC.SPEED, DC.TOTAL_DURATION})
    ctrl, st = make_ctrl(ad)
    res = ctrl.synthesize(req(tmp_path), target=None)
    assert res.strategy == "none" and res.target_duration is None
    assert res.meta == {"total_speedup": 1.0, "too_long": False}
    assert ad.requests[0].control is DC.NONE and not st.calls


# ---- Chính sách và capabilities ----


def test_policy_from_options() -> None:
    stage_cfg = {
        "duration": {
            "tolerance": 0.05,
            "max_attempts": 2,
            "min_speed": 1.0,
            "max_speed": 1.3,
            "max_total_speedup": 1.3,
            "sec_per_syllable": 0.22,
            "top_db": 40,
            "stretch_engine": "atempo",
            "fallback_post_stretch": True,
        }
    }
    assert policy_from_options(stage_cfg, {}).max_total_speedup == 1.3
    assert policy_from_options(stage_cfg, {"mix": {"max_atempo": 1.2}}).max_total_speedup == 1.2
    assert policy_from_options(stage_cfg, {"mix": {"max_atempo": 2.0}}).max_total_speedup == 1.3  # chỉ siết
    assert policy_from_options({}, {"mix": {"max_atempo": 0.8}}).max_total_speedup == 1.0
    with pytest.raises(AdapterError) as ei:
        policy_from_options({"duration": {"speech_top_db": 40}}, {})
    assert ei.value.code == "INVALID_ADAPTER_PARAMS"
    for bad in (
        {"min_speed": 1.4, "max_speed": 1.3},
        {"max_attempts": 0},
        {"tolerance": -0.1},
        {"stretch_engine": "sox"},
        {"sec_per_syllable": 0},
    ):
        with pytest.raises(AdapterError):
            policy_from_options({"duration": bad}, {})


def test_policy_from_repo_config(pipeline_cfg: dict[str, Any]) -> None:
    from dubcore.core.registry import resolve_stage

    st = resolve_stage(pipeline_cfg, "tts", "gpu12", preset="f5tts_vi")
    p = policy_from_options(st, {"mix": {"max_atempo": 1.3}})
    assert p == DurationPolicy()


def test_supported_modes_and_factor_range() -> None:
    f5 = FakeTTS(1, {DC.SPEED, DC.TOTAL_DURATION}, speed_range=(0.7, 1.5)).capabilities
    assert supported_duration_modes(f5) == [1, 2]
    assert duration_factor_range(f5, 1.3) == (0.77, 1.43)
    emb = FakeTTS(1, {DC.TOKENS}, duration_embedding=True).capabilities
    assert supported_duration_modes(emb) == [1, 2, 3]
    plain = FakeTTS(1, set()).capabilities
    assert duration_factor_range(plain, 1.3) == (0.77, 2.0)
    assert duration_factor_range(plain, 2.0) == (0.5, 2.0)
    wide = FakeTTS(1, {DC.SPEED}, speed_range=(0.3, 3.0)).capabilities
    assert duration_factor_range(wide, 1.3) == (0.77, 2.0)


def test_total_speedup_never_exceeds_budget_random(caplog: pytest.LogCaptureFixture) -> None:
    """3.000 tổ hợp ngẫu nhiên (adapter, mức, độ dài, khe, sai số ước lượng): total_speedup <= 1,3.
    File tạm đặt trên tmpfs (/dev/shm) nếu có: vài nghìn file nhỏ trên ổ HDD đang bận rất chậm."""
    import tempfile

    caplog.set_level("ERROR", logger="dubcore.tts.duration")
    shm = Path("/dev/shm")
    tmp_root = str(shm) if shm.is_dir() and os.access(shm, os.W_OK) else None
    rng = random.Random(1234)
    control_sets = [
        set(),
        {DC.SPEED},
        {DC.TOTAL_DURATION},
        {DC.TOKENS},
        {DC.SPEED, DC.TOTAL_DURATION},
        {DC.SPEED, DC.TOKENS},
    ]
    with tempfile.TemporaryDirectory(dir=tmp_root, prefix="dubcore-test-") as d:
        base = Path(d)
        for i in range(3000):
            controls = rng.choice(control_sets)
            natural = rng.uniform(0.4, 9.0)
            ad = FakeTTS(
                natural,
                set(controls),
                speed_range=rng.choice([(0.7, 1.5), (0.5, 2.0), (0.9, 1.2)]),
                duration_embedding=rng.random() < 0.3,
                native_error=rng.uniform(-0.15, 0.25),
                sr=200,
            )
            ctrl, _ = make_ctrl(
                ad,
                natural_estimate=natural * rng.uniform(0.6, 1.5),
                policy=DurationPolicy(max_attempts=rng.choice([1, 2, 3])),
            )
            target = rng.uniform(0.5, 8.0)
            factor = rng.uniform(0.5, 2.0) if rng.random() < 0.15 else None
            res = ctrl.synthesize(
                TTSRequest(text="x", out_path=base / f"{i}.wav"),
                target,
                duration_mode=rng.choice([1, 2, 3]),
                duration_factor=factor,
            )
            assert res.meta["total_speedup"] <= 1.3 + 1e-6, (i, res.meta, res.strategy)
            # phần nén S2M thật (TOKENS) nằm trong total_speedup: tích với post_stretch không vượt ngân sách
            s2m = float(res.meta.get("s2m_speedup") or 1.0)
            assert s2m * float(res.meta.get("stretch", 1.0)) <= 1.3 + 1e-3, (i, res.meta)
            if res.meta["too_long"]:
                assert res.duration > target * 1.05


# ---- Đo và co giãn thật (ffmpeg) ----


class ToneTTS(FakeTTS):
    """Sinh sóng sin thật 24 kHz kèm lặng đầu 0,4 s và cuối 0,6 s (writer là fixture tone)."""

    def __init__(self, natural: float, controls: set[DC], writer: Any) -> None:
        super().__init__(natural, controls, sr=24_000)
        self.writer = writer

    def synthesize(self, req: TTSRequest) -> TTSResult:
        res = super().synthesize(req)
        self.writer(req.out_path, res.duration, sr=24_000, lead=0.4, tail=0.6)
        return res


def test_real_trim_measure_and_stretch(tmp_path: Path, require_ffmpeg: str, tone: Any) -> None:
    ad = ToneTTS(3.0, set(), tone)
    ctrl = DurationController(ad)  # type: ignore[arg-type]
    res = ctrl.synthesize(req(tmp_path), target=2.7, duration_mode=2)
    assert res.strategy == "post_stretch"
    assert res.meta["stretch"] == pytest.approx(3.0 / 2.7, abs=0.02)
    assert res.duration == pytest.approx(2.7, abs=0.06)
    assert speech_span(res.wav_path) == pytest.approx(res.duration, abs=1e-6)
    info = sf.info(str(res.wav_path))
    assert info.samplerate == 24_000 and info.channels == 1 and info.subtype == "PCM_16"
    # trim chừa tối đa 50 ms mỗi bên quanh phần có tiếng (speech_bounds theo khung 25 ms nên đo dư tới ~35 ms)
    assert res.duration <= info.duration <= res.duration + 0.1 + 1e-3
    assert res.meta["too_long"] is False


def test_real_regenerate_trims_silence(tmp_path: Path, tone: Any) -> None:
    ad = ToneTTS(2.0, {DC.SPEED}, tone)
    res = DurationController(ad).synthesize(req(tmp_path), target=2.7, duration_mode=1)  # type: ignore[arg-type]
    assert res.attempts == 1 and 2.0 <= res.duration <= 2.05  # khung 25 ms: đo dư tối đa ~35 ms
    assert sf.info(str(res.wav_path)).duration == pytest.approx(res.duration + 0.1, abs=0.002)


def test_stretcher_engines(tmp_path: Path, require_ffmpeg: str, tone: Any) -> None:
    src = tone(tmp_path / "a.wav", 2.0, sr=24_000)
    for engine in ("atempo", "rubberband"):
        st = Stretcher(engine)
        assert st.engine in ("atempo", "rubberband")
        dst = tmp_path / f"{engine}.wav"
        st.stretch(src, dst, 1.25)
        assert sf.info(str(dst)).duration == pytest.approx(1.6, abs=0.05)
    st = Stretcher("atempo")
    st.stretch(src, tmp_path / "big.wav", 2.5)  # ngoài [0,5; 2,0]: nối nhiều atempo
    assert sf.info(str(tmp_path / "big.wav")).duration == pytest.approx(0.8, abs=0.05)


def test_stretcher_ffmpeg_failure_is_ffmpeg_failed(tmp_path: Path, require_ffmpeg: str) -> None:
    bad = tmp_path / "not_audio.wav"
    bad.write_text("không phải wav", encoding="utf-8")
    with pytest.raises(AdapterError) as ei:
        Stretcher("atempo").stretch(bad, tmp_path / "out.wav", 1.2)
    assert ei.value.code == "FFMPEG_FAILED" and "stderr_tail" in ei.value.details
    assert not (tmp_path / "out.stretch.wav").exists()
    with pytest.raises(AdapterError) as ei:
        Stretcher("atempo", ffmpeg="/khong/co/ffmpeg").stretch(bad, tmp_path / "out.wav", 1.2)
    assert ei.value.code == "FFMPEG_FAILED"


def test_empty_audio_from_adapter_is_reported(tmp_path: Path) -> None:
    class SilentTTS(FakeTTS):
        def synthesize(self, req: TTSRequest) -> TTSResult:
            res = super().synthesize(req)
            sf.write(str(req.out_path), np.zeros(24_000, np.float32), 24_000, subtype="PCM_16")
            return res

    with pytest.raises(AdapterError) as ei:
        DurationController(SilentTTS(1.0, set())).synthesize(req(tmp_path), target=2.0)  # type: ignore[arg-type]
    assert ei.value.code == "EMPTY_AUDIO"
