"""Khớp thời lượng dùng chung cho mọi adapter TTS (``dubcore.duration`` là bí danh).

Adapter chỉ đưa "núm" (speed, total_duration, tokens); chính sách nằm ở đây.
Bảng chọn chiến lược:
  có duration_factor (người dùng đặt, chỉ mức 1): sinh một lần với speed = 1 / duration_factor
  mức 1: regenerate nếu adapter có SPEED, không thì post_stretch
  mức 2: native nếu có TOTAL_DURATION hoặc TOKENS, không thì như mức 1
  mức 3: native kèm embedding nếu duration_embedding, không thì hạ về mức 2
  sau mọi chiến lược (trừ none): còn dài hơn đích quá tolerance thì post_stretch
  target=None (nghe thử): none, sinh tự do (mục Giao diện nội bộ, DurationController)
Native:
  TOTAL_DURATION (F5-TTS): đích = ước lượng tự nhiên E nếu E <= khe, không thì max(khe, E /
    max_total_speedup); tốc độ ngầm (implied_speed) = E / đích, là ước lượng.
  TOKENS (IndexTTS, docs/adr/0996): gửi KHE làm target_duration kèm extra natural_estimate = E; adapter để
    model nói hết câu ở độ dài tự nhiên (không cắt vì E thấp, không kéo cho đầy khe) và chỉ nén ở S2M phần
    vượt khe. implied_speed = meta.s2m_speedup (mức nén S2M thật), nên post_stretch và atempo của mix chỉ dùng
    phần ngân sách còn lại. Model không tự dừng (meta.capped) thì sinh lại một lần với seed + 1 (và mẫu dự
    phòng extra retry_ref nếu có, ví dụ mẫu nhân vật đã làm sạch khi câu dùng mẫu theo câu), giữ lần model tự
    dừng.
Ngân sách chung (canon mục 18): speed × tốc độ ngầm của native × post_stretch × atempo của mix
không vượt max_total_speedup. Vẫn dài hơn khe thì meta.too_long = True để khâu tts đặt
flags.too_long cho khâu dịch rút gọn. Mọi độ dài đo bằng speech_span (dubcore.core.audio_utils).
"""

from __future__ import annotations

import logging
import math
import shutil
from dataclasses import dataclass, replace
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Mapping

from dubcore.core.audio_utils import estimate_speech_seconds, speech_span, trim_silence
from dubcore.core.ffmpeg import atempo_filter, ffmpeg_bin, has_filter, run_ffmpeg
from dubcore.core.interfaces import (
    AdapterError,
    TTSAdapter,
    TTSCapabilities,
    TTSRequest,
    TTSResult,
    VoiceRef,
    is_oom,
)
from dubcore.core.interfaces import DurationControl as DC

log = logging.getLogger(__name__)

STRETCH_ENGINES = ("atempo", "rubberband")
NATURAL_ESTIMATE_KEY = "natural_estimate"   # TTSRequest.extra cho TOKENS: ước lượng độ dài tự nhiên (giây)
RETRY_REF_KEY = "retry_ref"                 # TTSRequest.extra: VoiceRef dùng khi sinh lại câu chạm trần
RETRY_SEED_STEP = 1


class Strategy(str, Enum):
    NONE = "none"                  # sinh tự nhiên (benchmark tốc độ nói tự nhiên)
    REGENERATE = "regenerate"      # mức 1: sinh, đo, sinh lại với hệ số tốc độ
    NATIVE = "native"              # mức 2 và 3: total_duration (F5) hoặc tokens (IndexTTS)
    POST_STRETCH = "post_stretch"  # sinh tự nhiên rồi co bằng ffmpeg, dự phòng cuối


@dataclass(frozen=True)
class DurationPolicy:
    tolerance: float = 0.05          # lệch cho phép so với đích
    max_attempts: int = 2            # mức 1: tổng số lần sinh, gồm lần đầu
    min_speed: float = 1.0           # tự động không làm chậm (canon mục 8); duration_factor thủ công bỏ sàn
    max_speed: float = 1.3
    max_total_speedup: float = 1.3   # ngân sách chung tts + mix (canon mục 18)
    sec_per_syllable: float = 0.22   # tốc độ nói tự nhiên; hiệu chỉnh theo preset trong GĐ1 (chiến lược none)
    top_db: float = 40.0             # ngưỡng của speech_span (canon mục 18)
    stretch_engine: str = "atempo"   # atempo | rubberband
    fallback_post_stretch: bool = True

    def __post_init__(self) -> None:
        if not (self.max_total_speedup >= 1.0 and self.max_attempts >= 1 and self.tolerance >= 0
                and 0 < self.min_speed <= self.max_speed and self.sec_per_syllable > 0
                and self.stretch_engine in STRETCH_ENGINES):
            raise AdapterError("INVALID_ADAPTER_PARAMS", f"tts.duration không hợp lệ: {self}")


def policy_from_options(stage_cfg: Mapping[str, Any], job_options: Mapping[str, Any]) -> DurationPolicy:
    d = dict(stage_cfg.get("duration") or {})
    budget = float(d.get("max_total_speedup", 1.3))
    user = ((job_options or {}).get("mix") or {}).get("max_atempo")
    if user is not None:
        budget = min(budget, float(user))  # options.mix.max_atempo chỉ siết ngân sách, không nới
    d["max_total_speedup"] = max(1.0, budget)
    try:
        return DurationPolicy(**d)
    except TypeError as e:  # khoá lạ trong khối duration của YAML
        raise AdapterError("INVALID_ADAPTER_PARAMS", f"tts.duration: {e}") from e


def supported_duration_modes(caps: TTSCapabilities) -> list[int]:
    """Cho GET /system/capabilities. Mức 1 và 2 luôn chạy được nhờ post_stretch dự phòng."""
    modes = [1, 2]
    if caps.duration_embedding and DC.TOKENS in caps.duration_controls:
        modes.append(3)
    return modes


def duration_factor_range(caps: TTSCapabilities, max_total_speedup: float = 1.3) -> tuple[float, float]:
    """duration_factor_range theo adapter (canon mục 18, 19); speed = 1 / duration_factor. Adapter không
    có SPEED thì áp bằng atempo (0,5 đến 2,0). Phía nhanh luôn bị chặn bởi ngân sách tăng tốc."""
    lo, hi = 0.5, 2.0
    if DC.SPEED in caps.duration_controls and caps.speed_range is not None:
        lo, hi = caps.speed_range
    lo, hi = max(lo, 0.5), min(hi, 2.0, max_total_speedup)
    return round(1.0 / hi, 2), round(1.0 / lo, 2)


class Stretcher:
    """Co giãn giữ cao độ bằng ffmpeg. rubberband cần ffmpeg build với --enable-librubberband."""

    def __init__(self, engine: str = "atempo", ffmpeg: str | None = None) -> None:
        self.ffmpeg = ffmpeg or ffmpeg_bin()
        self.engine = engine
        if engine == "rubberband" and not self._has_filter("rubberband"):
            log.warning("ffmpeg không có filter rubberband, chuyển sang atempo")
            self.engine = "atempo"

    def _has_filter(self, name: str) -> bool:
        return has_filter(name, self.ffmpeg)

    def stretch(self, src: Path, dst: Path, tempo: float) -> None:
        # atempo nhận [0.5, 100]; trên 2.0 sẽ bỏ mẫu, nên ngoài [0,5; 2,0] thì nối nhiều atempo.
        # DurationController chỉ gọi với 0.5 <= tempo <= max_total_speedup.
        flt = f"rubberband=tempo={tempo:.4f}" if self.engine == "rubberband" else atempo_filter(tempo)
        tmp = dst.with_name(dst.stem + ".stretch.wav")
        try:
            run_ffmpeg(["-i", str(src), "-filter:a", flt, str(tmp)], ffmpeg=self.ffmpeg)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
        tmp.replace(dst)


class DurationController:
    def __init__(self, adapter: TTSAdapter, policy: DurationPolicy | None = None,
                 stretcher: Stretcher | None = None,
                 measure: Callable[[Path], float] | None = None,
                 trim: Callable[[Path], object] | None = None,
                 estimate: Callable[[str], float] | None = None) -> None:
        self.adapter = adapter
        self.caps = adapter.capabilities
        self.policy = p = policy or DurationPolicy()
        self.stretcher = stretcher or Stretcher(p.stretch_engine)
        self.measure = measure or (lambda path: speech_span(path, p.top_db))
        self.trim = trim or (lambda path: trim_silence(path, p.top_db))
        self.estimate = estimate or (lambda text: estimate_speech_seconds(text, p.sec_per_syllable))

    def choose(self, duration_mode: int, override: Strategy | None = None) -> Strategy:
        ctl = self.caps.duration_controls
        has_native = bool(ctl & {DC.TOTAL_DURATION, DC.TOKENS})
        if override is not None:
            if override is Strategy.REGENERATE and DC.SPEED not in ctl:
                raise AdapterError("DURATION_STRATEGY_UNSUPPORTED", f"{self.adapter.name}: không có speed")
            if override is Strategy.NATIVE and not has_native:
                raise AdapterError("DURATION_STRATEGY_UNSUPPORTED", f"{self.adapter.name}: không tự khớp")
            return override
        if duration_mode == 3:
            if self.caps.duration_embedding:
                return Strategy.NATIVE
            log.warning("%s không có mức 3, hạ về mức 2", self.adapter.name)
            duration_mode = 2
        if duration_mode == 2 and has_native:
            return Strategy.NATIVE
        if DC.SPEED in ctl:
            return Strategy.REGENERATE
        return Strategy.POST_STRETCH

    def synthesize(self, req: TTSRequest, target: float | None, duration_mode: int = 2,
                   override: Strategy | None = None, duration_factor: float | None = None) -> TTSResult:
        if target is None:  # nghe thử: sinh tự do, không có khe để khớp
            return self._free(req, duration_factor)
        if target <= 0:
            raise AdapterError("INVALID_TARGET_DURATION", f"target={target}")
        if duration_factor is not None:  # người dùng đặt (chỉ mức 1, canon mục 5 và 18)
            strategy = self._manual_strategy()
            res = self._manual(req, duration_factor)
        else:
            strategy = self.choose(duration_mode, override)
            if strategy is Strategy.REGENERATE:
                res = self._regenerate(req, target)
            elif strategy is Strategy.NATIVE:
                res = self._native(req, target, duration_mode == 3 and self.caps.duration_embedding)
            else:
                res = self._gen(req, DC.NONE)
            if strategy is Strategy.POST_STRETCH or (
                    strategy is not Strategy.NONE and self.policy.fallback_post_stretch):
                res = self._post_stretch(res, target)
        res.strategy = strategy.value
        res.target_duration = target
        res.meta["fit_error"] = round(res.duration / target - 1.0, 4)
        res.meta["total_speedup"] = round(self._pre_speedup(res) * res.meta.get("stretch", 1.0), 4)
        res.meta["too_long"] = res.duration > target * (1.0 + self.policy.tolerance)
        return res

    def _free(self, req: TTSRequest, duration_factor: float | None) -> TTSResult:
        """target=None: chiến lược none (hoặc chỉ áp duration_factor nếu có), không gắn too_long."""
        if duration_factor is not None:
            strategy = self._manual_strategy()
            res = self._manual(req, duration_factor)
        else:
            strategy = Strategy.NONE
            res = self._gen(req, DC.NONE)
        res.strategy = strategy.value
        res.target_duration = None
        res.meta["total_speedup"] = round(self._pre_speedup(res) * res.meta.get("stretch", 1.0), 4)
        res.meta["too_long"] = False
        return res

    def _manual_strategy(self) -> Strategy:
        return Strategy.REGENERATE if DC.SPEED in self.caps.duration_controls else Strategy.POST_STRETCH

    def _gen(self, req: TTSRequest, control: DC, **changes: Any) -> TTSResult:
        res = self.adapter.synthesize(replace(req, control=control, **changes))
        self.trim(res.wav_path)                    # cắt lặng đầu cuối, chừa 50 ms (canon mục 18)
        res.duration = self.measure(res.wav_path)  # luôn đo lại từ file, không tin số adapter báo
        return res

    @staticmethod
    def _pre_speedup(res: TTSResult) -> float:
        """Phần tăng tốc trước post_stretch: speed của núm SPEED nhân tốc độ ngầm của native."""
        speed = res.speed if res.control is DC.SPEED else 1.0
        return speed * float(res.meta.get("implied_speed", 1.0))

    def _speed_bounds(self) -> tuple[float, float]:
        lo = self.policy.min_speed
        hi = min(self.policy.max_speed, self.policy.max_total_speedup)
        if self.caps.speed_range is not None:
            lo, hi = max(lo, self.caps.speed_range[0]), min(hi, self.caps.speed_range[1])
        return lo, max(lo, hi)

    def _manual(self, req: TTSRequest, duration_factor: float) -> TTSResult:
        """speed = 1 / duration_factor, kẹp theo capabilities và ngân sách. Bỏ min_speed vì đây là
        lựa chọn có chủ ý của người dùng. Sinh một lần, không kéo về khe."""
        if not 0.5 <= duration_factor <= 2.0:
            raise AdapterError("INVALID_DURATION_FACTOR", f"duration_factor={duration_factor}")
        has_speed = DC.SPEED in self.caps.duration_controls
        lo, hi = 0.5, 2.0
        if has_speed and self.caps.speed_range is not None:
            lo, hi = self.caps.speed_range
        speed = min(max(1.0 / duration_factor, lo), hi, self.policy.max_total_speedup)
        if has_speed:
            res = self._gen(req, DC.SPEED, speed=speed)
        else:
            res = self._gen(req, DC.NONE)
            if abs(speed - 1.0) > 1e-3:
                self._stretch(res, speed)
        res.meta["duration_factor"] = duration_factor
        return res

    def _regenerate(self, req: TTSRequest, target: float) -> TTSResult:
        lo, hi = self._speed_bounds()
        tmp_dir = req.out_path.parent / "tmp"  # tts/tmp/ theo canon mục 2
        tmp_dir.mkdir(parents=True, exist_ok=True)
        tries: list[TTSResult] = []
        speed = min(max(1.0, lo), hi)
        for attempt in range(1, self.policy.max_attempts + 1):
            out = req.out_path if attempt == 1 else tmp_dir / f"{req.out_path.stem}.try{attempt}.wav"
            res = self._gen(req, DC.SPEED, speed=speed, out_path=out)
            tries.append(res)
            ratio = res.duration / target
            if abs(ratio - 1.0) <= self.policy.tolerance:
                break
            new_speed = min(hi, max(lo, speed * ratio))  # thời lượng tỉ lệ nghịch với tốc độ
            if abs(new_speed - speed) < 1e-3:
                break  # chạm trần hoặc sàn: sinh lại vô ích
            speed = new_speed
        best = min(tries, key=lambda r: abs(r.duration - target))
        best.attempts = len(tries)
        if best.wav_path != req.out_path:
            shutil.move(str(best.wav_path), str(req.out_path))
            best.wav_path = req.out_path
        for r in tries:
            if r is not best and r.wav_path != req.out_path:
                r.wav_path.unlink(missing_ok=True)
        return best

    def _native(self, req: TTSRequest, target: float, embedding: bool) -> TTSResult:
        natural = self.estimate(req.text)
        if DC.TOTAL_DURATION not in self.caps.duration_controls:
            return self._native_tokens(req, target, embedding, natural)
        # Đích của núm: câu tự nhiên ngắn hơn khe thì giữ tốc độ tự nhiên (mix đệm lặng, canon mục 8);
        # dài hơn khe thì nén, nhưng tốc độ ngầm không vượt ngân sách. Phần dư còn lại: post_stretch
        # trong phần ngân sách còn lại, rồi cờ too_long.
        if natural <= target:
            native_target = natural
        else:
            native_target = max(target, natural / self.policy.max_total_speedup)
        res = self._gen(req, DC.TOTAL_DURATION, target_duration=native_target,
                        use_duration_embedding=embedding)
        res.meta["native_target"] = round(native_target, 3)
        # tốc độ ngầm là ước lượng, vẫn tính vào ngân sách
        res.meta["implied_speed"] = round(max(1.0, natural / native_target), 4)
        return res

    def _native_tokens(self, req: TTSRequest, target: float, embedding: bool, natural: float) -> TTSResult:
        """TOKENS ở chế độ vừa khe (docs/adr/0996): adapter nhận khe và ước lượng, nói hết câu, chỉ nén phần
        vượt khe; implied_speed là mức nén S2M thật. Chạm trần (model không tự dừng) thì sinh lại một lần."""
        extra = {k: v for k, v in req.extra.items() if k != RETRY_REF_KEY}
        extra[NATURAL_ESTIMATE_KEY] = round(max(natural, 0.05), 3)
        res = self._gen(req, DC.TOKENS, target_duration=target, use_duration_embedding=embedding, extra=extra)
        if res.meta.get("capped"):
            res = self._retry_capped(req, res, target, embedding, extra)
        res.meta["native_target"] = round(target, 3)
        res.meta["natural_estimate"] = round(natural, 3)
        res.meta["implied_speed"] = round(max(1.0, float(res.meta.get("s2m_speedup") or 1.0)), 4)
        return res

    def _retry_capped(self, req: TTSRequest, first: TTSResult, target: float, embedding: bool,
                      extra: dict[str, Any]) -> TTSResult:
        """Lần đầu chạm trần: sinh lại với seed + 1 (mẫu dự phòng nếu có) vào tts/tmp, giữ lần tự dừng. Cả hai
        cùng chạm trần thì giữ lần đầu. Lỗi ở lần sinh lại (trừ OOM) không làm hỏng câu."""
        seed = (req.seed if req.seed is not None else 0) + RETRY_SEED_STEP
        alt = req.extra.get(RETRY_REF_KEY)
        ref = alt if isinstance(alt, VoiceRef) else req.ref
        tmp_dir = req.out_path.parent / "tmp"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        out = tmp_dir / f"{req.out_path.stem}.retry.wav"
        first.meta.update(retried=True, retry_seed=seed)
        first.attempts = 2
        try:
            second = self._gen(req, DC.TOKENS, target_duration=target, use_duration_embedding=embedding,
                               extra=extra, seed=seed, ref=ref, out_path=out)
        except Exception as e:
            if is_oom(e):
                raise
            out.unlink(missing_ok=True)
            log.warning("sinh lại câu chạm trần lỗi, giữ lần đầu: %s", e)
            first.meta["retry_capped"] = None
            return first
        if second.meta.get("capped"):
            out.unlink(missing_ok=True)
            first.meta["retry_capped"] = True
            return first
        shutil.move(str(second.wav_path), str(req.out_path))
        second.wav_path = req.out_path
        second.attempts = 2
        second.meta.update(retried=True, retry_seed=seed, retry_capped=False, seed_used=seed,
                           retry_ref_used=ref is not req.ref, first_capped=True)
        return second

    def _post_stretch(self, res: TTSResult, target: float) -> TTSResult:
        ratio = res.duration / target
        if ratio <= 1.0 + self.policy.tolerance:
            return res  # vừa hoặc ngắn hơn khe: mix đệm lặng, không làm chậm
        room = self.policy.max_total_speedup / max(1.0, self._pre_speedup(res))
        tempo = min(ratio, room)
        if tempo > 1.0 + 1e-3:
            self._stretch(res, tempo)
        return res

    def _stretch(self, res: TTSResult, tempo: float) -> None:
        # Làm tròn XUỐNG 4 chữ số trước khi áp: meta.stretch đúng bằng hệ số đã áp và tích ghi trong
        # meta.total_speedup không vượt ngân sách vì làm tròn lên (docs/adr/0107).
        tempo = math.floor(tempo * 1e4 + 1e-6) / 1e4
        self.stretcher.stretch(res.wav_path, res.wav_path, tempo)
        self.trim(res.wav_path)
        res.duration = self.measure(res.wav_path)
        res.meta["stretch"] = tempo


# Dùng trong khâu tts (dubcore.tts.run(job_dir, cfg, progress); stage_cfg = cfg["stages"]["tts"]):
#   adapter = registry.create_from_config("tts", stage_cfg); adapter.load()
#   ctrl = DurationController(adapter, policy_from_options(stage_cfg, cfg["options"]))
#   res = ctrl.synthesize(
#       TTSRequest(text=seg["vi"], out_path=job_dir / "tts" / f"{seg['id']}.wav",
#                  ref=voice_ref_for(job, seg), seed=stage_cfg.get("seed")),
#       # voice_ref_for: voice_mode clone -> refs/SPK_n.wav; clone_per_line (cần capabilities.clone_per_line)
#       # -> đoạn gốc của chính câu, text = seg["text"]; câu quá ngắn hoặc ồn thì lùi về refs/SPK_n.wav.
#       target=seg["end"] - seg["start"], duration_mode=cfg["options"]["tts"]["duration_mode"],
#       duration_factor=task_params.get("duration_factor"))   # chỉ tác vụ synthesize ở mức 1
#   seg["tts"] nhận: duration, target_duration, duration_mode, speed, adapter (tên preset), strategy,
#   total_speedup, stretch; seg["flags"]["too_long"] = res.meta["too_long"]. Tên preset TTS của lần chạy
#   (cfg["preset"]) ghi vào job.json để output và job_metrics mang tts_adapter (canon mục 19).
#   Mix: MixClip(pre_speedup=seg["tts"]["total_speedup"]);
#   atempo = min(max_total_speedup / max(1, pre_speedup), max(1, duration / target));
#   ghi seg["tts"]["mix_atempo"] để metric đọc đúng hệ số đã áp.
#
# Các kết quả của code khung (adapter giả, hàm đo giả, Stretcher giả) được kiểm lại trong
# dubcore/tests/test_core_duration.py: mức 1 câu 3,0 s vào khe 2,7 s: 2 lần sinh, speed 1,111; câu 5,0 s:
# speed chạm 1,3, too_long; câu 2,0 s: 1 lần sinh, speed 1,0; native ước lượng 3,5 / 5,0 / 2,0 s với khe
# 2,7 s: đích 2,7 / 3,846 / 2,0 s; duration_factor 1,25 -> speed 0,8; 0,5 -> 1,3;
# 3,0 -> INVALID_DURATION_FACTOR;
# 3.000 tổ hợp ngẫu nhiên: total_speedup không vượt 1,3. speech_span, trim_silence và Stretcher thật
# (ffmpeg atempo) kiểm trên wav tổng hợp.

__all__ = [
    "STRETCH_ENGINES", "DurationController", "DurationPolicy", "Strategy", "Stretcher",
    "duration_factor_range", "policy_from_options", "supported_duration_modes",
]
