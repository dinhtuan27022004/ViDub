"""Nghe lại giọng Việt (docs/adr/1014): chép lại câu vừa sinh bằng một ASR tiếng Việt ("giám khảo"), đo CER so
với lời Việt của câu, câu đọc sai thì sinh lại và giữ lần tốt nhất.

Dùng trong khâu tts và tác vụ synthesize (dubcore.tts.stage), cùng tiến trình (và venv) với adapter TTS:

    verifier = Verifier.from_cfg(cfg["stages"]["tts"], cfg["paths"])   # chưa nạp model
    verifier.load()                       # nạp giám khảo một lần; lỗi thì cảnh báo và tắt nghe lại
    checks = verifier.check([(wav, vi), ...])   # chấm theo lô; None khi giám khảo không dùng được
    verifier.needs_retake(check)          # sinh lại: theo âm tiết sai (max_syllable_error_rate) hoặc CER
    verifier.passed(check)                # khớp lời (cờ voice_mismatch): CER <= max_cer hoặc < min_errors

Cấu hình stages.tts.verify (configs/pipeline.yaml), mọi khoá có mặc định:
  enabled         bật nghe lại (mặc định false: khối tts không khai báo thì không nghe lại)
  judge           phowhisper_small | phowhisper_large | mock
  model_path      thư mục model (mặc định <paths.models_dir>/PhoWhisper-small hoặc PhoWhisper-large)
  device          auto | cuda | cuda:N | cpu. auto: GPU khi còn trống ít nhất gpu_min_free_gb sau khi đã nạp
                  model TTS, không thì CPU. Hết VRAM lúc nạp hay lúc chấm thì chuyển sang CPU.
  gpu_min_free_gb VRAM trống tối thiểu để auto chọn GPU (chừa chỗ cho phần kích hoạt của model TTS)
  batch_size      số câu mỗi lô chấm
  max_syllable_error_rate
                  khi đặt (docs/adr/1027): lần sinh có số âm tiết sai (thay, thiếu, thừa, tính cả sai
                  dấu thanh) lớn hơn floor(số âm tiết × tỉ lệ này) thì được sinh lại, và lần được giữ là lần
                  ít âm tiết sai nhất. Không đặt thì chỉ sinh lại câu "đọc chưa khớp lời" như ADR 1014. Cờ
                  voice_mismatch vẫn theo max_cer và min_errors.
  retakes         danh sách thay đổi cho lần sinh lại thứ 2, 3, ... (xoay vòng), mỗi phần tử có thể có
                  emotion_alpha (0–1: mức theo cảm xúc câu gốc, không vượt alpha của câu; 0 là bỏ mẫu cảm
                  xúc) và temperature (0–2]. Lần sinh lại khác cấu hình ít lặp lại đúng lỗi của lần trước
                  hơn chỉ đổi seed (docs/adr/1027). Rỗng: chỉ đổi seed (và mẫu dự phòng) như ADR 1014.
  max_cer         ngưỡng CER; câu có CER lớn hơn (và ít nhất min_errors ký tự sai) là "đọc chưa khớp lời"
  min_errors      số ký tự sai tối thiểu để coi là sai (câu rất ngắn: một chữ nghe nhầm không đáng sinh lại)
  max_attempts    tổng số lần sinh của một câu, gồm lần đầu (3 = sinh lại tối đa 2 lần)
  cpu_threads     số luồng torch khi giám khảo chạy CPU (mặc định để nguyên)
  params          tham số riêng của giám khảo (mock: fail_rate)

Chuẩn hoá trước khi đo (cer_text): normalize_vi (số, ngày, viết tắt, ký hiệu thành chữ, đúng front-end của
TTS), chữ thường NFC, bỏ dấu câu, đặt dấu thanh của "oa, oe, uy" cuối âm tiết theo một kiểu (hoà = hòa, thuỷ =
thủy) và "y" đứng một mình sau phụ âm đầu thành "i" (lý = lí, kỹ = kĩ). Áp cho cả lời Việt lẫn bản chép của
giám khảo, nên khác biệt cách viết không tính là lỗi. CER = khoảng cách Levenshtein theo ký tự (kể cả dấu
cách) / số ký tự của lời Việt đã chuẩn hoá; ảo giác (giám khảo chép ra nhiều chữ hơn) làm CER vượt 1. Số âm
tiết sai = khoảng cách Levenshtein theo âm tiết trên cùng chuỗi đã chuẩn hoá: "dạ" đọc thành "dợ" là 1 âm tiết
sai dù chỉ lệch 1 ký tự.

Giám khảo thật nằm ở dubcore.adapters.judge (torch, transformers chỉ nạp trong load()); giám khảo giả ở
dubcore.adapters.mock.judge (profile dev, CI). Hàm main() chấm lại tts/*.wav của các job có sẵn (hiệu chỉnh
ngưỡng, không ghi job.json): python -m dubcore.tts.verify <job_dir>... --judge phowhisper_small --device cpu
"""

from __future__ import annotations

import argparse
import importlib
import json
import logging
import math
import re
import statistics
import sys
import time
import unicodedata
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any, Mapping, Protocol, Sequence

from dubcore.core.interfaces import AdapterError, free_cuda, is_oom
from dubcore.tts.vi_normalize import normalize_vi

log = logging.getLogger(__name__)

# tên giám khảo -> (module:lớp, thư mục model mặc định dưới paths.models_dir)
JUDGES: dict[str, tuple[str, str]] = {
    "phowhisper_small": ("dubcore.adapters.judge.phowhisper:PhoWhisperJudge", "PhoWhisper-small"),
    "phowhisper_large": ("dubcore.adapters.judge.phowhisper:PhoWhisperJudge", "PhoWhisper-large"),
    "mock": ("dubcore.adapters.mock.judge:MockJudge", ""),
}
DEVICES = ("auto", "cpu", "cuda")
# lần sinh lại thứ k dùng seed + 1000 × k (khác seed + 1 của lần sinh lại câu chạm trần, docs/adr/0996)
VERIFY_SEED_STEP = 1000
ASR_TEXT_MAX = 300           # bản chép ghi vào job.json cắt ở 300 ký tự (ảo giác có thể rất dài)
_TONES = frozenset("\u0300\u0301\u0303\u0309\u0323")   # huyền, sắc, ngã, hỏi, nặng (NFD)
_NON_WORD = re.compile(r"[\W_]+", re.UNICODE)
# "y" đứng một mình sau phụ âm đầu đọc như "i" (lý/lí, kỹ/kĩ, mỹ/mĩ); "ay", "ây", "uy" là vần khác.
_Y_AFTER_ONSET = re.compile(r"(?:b|c|ch|d|đ|g|gh|h|k|kh|l|m|n|ng|ngh|nh|p|ph|qu|r|s|t|th|tr|v|x)y")
# oa, oe, uy không có âm cuối: kiểu cũ đặt dấu ở nguyên âm đầu (hòa, khỏe, thủy), kiểu mới ở nguyên âm sau.
_GLIDE_END = re.compile(r".*(?:oa|oe|uy)")


# ---- chuẩn hoá và CER ----

def _canon_syllable(word: str) -> str:
    """Một kiểu viết cho các biến thể chính tả cùng cách đọc: dấu thanh của oa/oe/uy cuối âm tiết đặt ở nguyên
    âm sau, "y" đứng một mình sau phụ âm đầu thành "i". Từ khác giữ nguyên."""
    decomposed = unicodedata.normalize("NFD", word)
    tones = [c for c in decomposed if c in _TONES]
    base = unicodedata.normalize("NFC", "".join(c for c in decomposed if c not in _TONES))
    y_swap = _Y_AFTER_ONSET.fullmatch(base) is not None
    glide = len(tones) == 1 and _GLIDE_END.fullmatch(base) is not None
    if not (y_swap or glide) or len(tones) > 1:
        return word
    if y_swap:
        base = base[:-1] + "i"
    return unicodedata.normalize("NFC", base + "".join(tones))   # dấu thanh vào ký tự cuối


def cer_text(text: str) -> str:
    """Chuẩn hoá để đo CER, áp cho cả lời Việt và bản chép của giám khảo (xem docstring của module)."""
    t = normalize_vi(str(text or ""))
    t = unicodedata.normalize("NFC", t.lower())
    t = _NON_WORD.sub(" ", t)
    return " ".join(_canon_syllable(w) for w in t.split())


def edit_distance(ref: Sequence[str], hyp: Sequence[str]) -> int:
    """Khoảng cách Levenshtein (thay, thêm, bớt cùng giá 1) theo ký tự của hai chuỗi, hay theo phần tử của hai
    danh sách (âm tiết)."""
    if len(ref) < len(hyp):
        ref, hyp = hyp, ref
    if not hyp:
        return len(ref)
    prev = list(range(len(hyp) + 1))
    for i, a in enumerate(ref, start=1):
        cur = [i]
        for j, b in enumerate(hyp, start=1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a != b)))
        prev = cur
    return prev[-1]


@dataclass(frozen=True)
class Check:
    """Kết quả chấm một lần sinh: CER, số ký tự sai, số ký tự của lời Việt đã chuẩn hoá, bản chép thô, số âm
    tiết sai và số âm tiết của lời Việt."""

    cer: float
    errors: int
    ref_chars: int
    asr_text: str
    syllable_errors: int = 0
    syllables: int = 0


def score(text: str, asr_text: str) -> Check:
    """CER của bản chép so với lời Việt (cả hai qua cer_text)."""
    ref, hyp = cer_text(text), cer_text(asr_text)
    errors = edit_distance(ref, hyp)
    ref_syl = ref.split()
    return Check(cer=errors / max(1, len(ref)), errors=errors, ref_chars=len(ref),
                 asr_text=str(asr_text).strip(), syllable_errors=edit_distance(ref_syl, hyp.split()),
                 syllables=len(ref_syl))


# ---- giám khảo ----

@dataclass(frozen=True)
class JudgeItem:
    """Một file cần chép. text là lời Việt dự định đọc: chỉ giám khảo giả dùng để dựng bản chép; giám khảo
    thật KHÔNG được dùng (mồi ASR bằng lời đúng sẽ che mất lỗi đọc)."""

    wav_path: Path
    text: str


class Judge(Protocol):
    name: str
    device: str

    def load(self) -> None: ...

    def transcribe(self, items: Sequence[JudgeItem]) -> list[str]: ...

    def unload(self) -> None: ...


@dataclass(frozen=True)
class VerifyConfig:
    """stages.tts.verify (xem docstring của module)."""

    enabled: bool = False
    judge: str = "phowhisper_small"
    model_path: str | None = None
    device: str = "auto"
    gpu_min_free_gb: float = 3.0
    batch_size: int = 8
    max_cer: float = 0.35
    min_errors: int = 3
    max_attempts: int = 3
    max_syllable_error_rate: float | None = None
    retakes: tuple[Mapping[str, float], ...] = ()
    cpu_threads: int | None = None
    params: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        device_ok = self.device in DEVICES or self.device.startswith("cuda:")
        ok = (self.judge in JUDGES and device_ok and 0.0 <= self.gpu_min_free_gb <= 80.0
              and 1 <= self.batch_size <= 64 and 0.0 < self.max_cer <= 2.0 and 0 <= self.min_errors <= 50
              and 1 <= self.max_attempts <= 6 and (self.cpu_threads is None or self.cpu_threads >= 1)
              and (self.max_syllable_error_rate is None or 0.0 <= self.max_syllable_error_rate <= 1.0)
              and all(_valid_retake(r) for r in self.retakes)
              and isinstance(self.params, Mapping))
        if not ok:
            raise AdapterError("INVALID_ADAPTER_PARAMS", f"tts.verify không hợp lệ: {self}")

    @classmethod
    def from_cfg(cls, stage_cfg: Mapping[str, Any], paths: Mapping[str, Any] | None = None) -> VerifyConfig:
        """Đọc stages.tts.verify; model_path mặc định suy từ paths.models_dir và tên giám khảo."""
        raw = dict(stage_cfg.get("verify") or {})
        names = {f.name for f in fields(cls)}
        unknown = sorted(set(raw) - names)
        if unknown:
            raise AdapterError("INVALID_ADAPTER_PARAMS", f"tts.verify: khoá lạ {unknown}")
        raw["params"] = dict(raw.get("params") or {})
        retakes = raw.get("retakes") or ()
        if not isinstance(retakes, (list, tuple)) or not all(isinstance(r, Mapping) for r in retakes):
            raise AdapterError("INVALID_ADAPTER_PARAMS",
                               f"tts.verify.retakes phải là danh sách object: {retakes!r}")
        raw["retakes"] = tuple(dict(r) for r in retakes)
        if raw.get("cpu_threads") is not None:
            raw["cpu_threads"] = int(raw["cpu_threads"])
        try:
            cfg = cls(**raw)
        except (TypeError, ValueError) as e:
            raise AdapterError("INVALID_ADAPTER_PARAMS", f"tts.verify: {e}") from e
        if not cfg.model_path and JUDGES[cfg.judge][1]:
            models = (paths or {}).get("models_dir")
            if models:
                cfg = _replace(cfg, model_path=str(Path(str(models)) / JUDGES[cfg.judge][1]))
        return cfg


RETAKE_KEYS = ("emotion_alpha", "temperature")


def _valid_retake(change: Mapping[str, Any]) -> bool:
    """Một phần tử của retakes: chỉ emotion_alpha trong 0–1 và temperature trong (0, 2]."""
    if not isinstance(change, Mapping) or set(change) - set(RETAKE_KEYS):
        return False
    for key, value in change.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return False
        if key == "emotion_alpha" and not 0.0 <= float(value) <= 1.0:
            return False
        if key == "temperature" and not 0.0 < float(value) <= 2.0:
            return False
    return True


def retake_changes(cfg: VerifyConfig, attempt: int) -> dict[str, float]:
    """Thay đổi áp cho lần sinh thứ attempt (1 là lần đầu: không đổi): retakes[(attempt - 2) % số phần tử]."""
    if attempt <= 1 or not cfg.retakes:
        return {}
    return {k: float(v) for k, v in cfg.retakes[(attempt - 2) % len(cfg.retakes)].items()}


def _replace(cfg: VerifyConfig, **changes: Any) -> VerifyConfig:
    values = {f.name: getattr(cfg, f.name) for f in fields(cfg)}
    values.update(changes)
    return VerifyConfig(**values)


def create_judge(cfg: VerifyConfig) -> Judge:
    """Dựng giám khảo theo cấu hình (chưa nạp model). Module của giám khảo chỉ import khi cần."""
    target, _ = JUDGES[cfg.judge]
    module, _, cls_name = target.partition(":")
    cls = getattr(importlib.import_module(module), cls_name)
    if cfg.judge == "mock":
        return cls(**dict(cfg.params))
    return cls(name=cfg.judge, model_path=cfg.model_path or "", device=cfg.device,
               gpu_min_free_gb=cfg.gpu_min_free_gb, batch_size=cfg.batch_size, cpu_threads=cfg.cpu_threads,
               **dict(cfg.params))


# ---- chấm trong khâu tts ----

@dataclass
class VerifyStats:
    """Số đo gửi lên kênh metrics cuối khâu (dubcore.core.progress.emit_metrics)."""

    lines: int = 0             # số câu đã chấm (mỗi câu tính một lần)
    regenerated: int = 0       # số câu phải sinh lại ít nhất một lần
    retakes: int = 0           # tổng số lần sinh lại
    mismatched: int = 0        # số câu vẫn chưa khớp lời sau mọi lần sinh (flags.voice_mismatch)
    cer_sum: float = 0.0       # tổng CER của lần được giữ
    syllable_errors: int = 0   # tổng số âm tiết sai của lần được giữ
    syllables: int = 0         # tổng số âm tiết của các câu đã chấm
    asr_s: float = 0.0         # thời gian giám khảo chép (giây)
    regen_s: float = 0.0       # thời gian sinh lại (giây)
    load_s: float = 0.0


class Verifier:
    """Giám khảo và ngưỡng của một lượt chạy. Không bao giờ làm hỏng khâu: giám khảo lỗi thì tắt nghe lại."""

    def __init__(self, cfg: VerifyConfig, judge: Judge | None = None) -> None:
        self.cfg = cfg
        self.judge = judge
        self.ready = False
        self.error: str | None = None
        self.stats = VerifyStats()

    @classmethod
    def from_cfg(cls, stage_cfg: Mapping[str, Any], paths: Mapping[str, Any] | None = None) -> Verifier:
        cfg = VerifyConfig.from_cfg(stage_cfg, paths)
        return cls(cfg)

    @property
    def name(self) -> str:
        return self.cfg.judge

    @property
    def active(self) -> bool:
        return self.ready and self.judge is not None

    def load(self) -> None:
        """Nạp giám khảo một lần cho cả lượt chạy. Thiếu thư viện trong venv, thiếu model, lỗi GPU...: ghi
        cảnh báo, tắt nghe lại, khâu chạy tiếp như cũ."""
        if not self.cfg.enabled or self.ready:
            return
        t0 = time.monotonic()
        try:
            if self.judge is None:
                self.judge = create_judge(self.cfg)
            self.judge.load()
            self.ready = True
        except Exception as e:   # kể cả ImportError, OOM: giám khảo không bao giờ làm hỏng khâu
            self._disable(e, "không nạp được giám khảo nghe lại")
        self.stats.load_s += time.monotonic() - t0

    def _disable(self, exc: BaseException, what: str) -> None:
        self.error = f"{type(exc).__name__}: {exc}"[:500]
        log.warning("%s %s, bỏ qua bước nghe lại giọng Việt: %s", what, self.cfg.judge, self.error)
        judge, self.judge, self.ready = self.judge, None, False
        if judge is not None:
            try:
                judge.unload()
            except Exception:   # dọn dẹp hỏng cũng không được làm hỏng khâu
                pass
        if is_oom(exc) or "torch" in sys.modules:
            free_cuda()

    def check(self, items: Sequence[tuple[Path, str]]) -> list[Check] | None:
        """Chấm một lô (file wav, lời Việt). None khi không nghe lại được (tắt, hoặc giám khảo vừa lỗi: tắt
        luôn cho phần còn lại của lượt chạy)."""
        if not self.active or not items:
            return None
        assert self.judge is not None
        t0 = time.monotonic()
        try:
            texts = self.judge.transcribe([JudgeItem(Path(p), str(t)) for p, t in items])
            if len(texts) != len(items):
                raise RuntimeError(f"giám khảo trả {len(texts)} bản chép cho {len(items)} file")
        except Exception as e:
            self._disable(e, "giám khảo lỗi khi chép")
            return None
        finally:
            self.stats.asr_s += time.monotonic() - t0
        return [score(t, h) for (_, t), h in zip(items, texts)]

    def passed(self, check: Check) -> bool:
        """Câu khớp lời (seg.tts.verify.ok; sai thì flags.voice_mismatch): CER không quá max_cer, hoặc số
        ký tự sai dưới min_errors (câu rất ngắn). Chỉ câu lệch rõ mới bị gắn cờ cho người dùng xem lại."""
        return check.cer <= self.cfg.max_cer or check.errors < self.cfg.min_errors

    def needs_retake(self, check: Check) -> bool:
        """Lần sinh này nên sinh lại (còn lượt). Có max_syllable_error_rate: số âm tiết sai lớn hơn
        floor(số âm tiết × tỉ lệ), chặt hơn passed vì sinh lại rẻ hơn để người dùng nghe thấy chữ đọc sai
        (docs/adr/1027). Không có: như passed."""
        rate = self.cfg.max_syllable_error_rate
        if rate is not None and check.syllable_errors > allowed_syllable_errors(check.syllables, rate):
            return True
        return not self.passed(check)

    def unload(self) -> None:
        if self.judge is not None:
            try:
                self.judge.unload()
            except Exception as e:
                log.warning("dọn giám khảo nghe lại lỗi: %s", e)
        self.ready = False

    def metrics(self) -> dict[str, Any]:
        """Khoá verify_* của dòng metrics cuối khâu (runner gộp vào job_stages.metrics)."""
        s = self.stats
        if not self.cfg.enabled:
            return {"verify_enabled": False}
        out: dict[str, Any] = {
            "verify_enabled": True, "verify_judge": self.cfg.judge,
            "verify_device": getattr(self.judge, "device", None) if self.judge is not None else None,
            "verify_lines": s.lines, "verify_regenerated": s.regenerated, "verify_retakes": s.retakes,
            "verify_mismatch": s.mismatched,
            "verify_cer_mean": round(s.cer_sum / s.lines, 4) if s.lines else None,
            "verify_syllable_error_rate": round(s.syllable_errors / s.syllables, 4) if s.syllables else None,
            "verify_asr_s": round(s.asr_s, 2), "verify_regen_s": round(s.regen_s, 2),
            "verify_load_s": round(s.load_s, 2), "verify_s": round(s.asr_s + s.regen_s + s.load_s, 2),
        }
        if self.error:
            out["verify_error"] = self.error
        return out


def allowed_syllable_errors(syllables: int, rate: float) -> int:
    """Số âm tiết sai tối đa của một câu có ``syllables`` âm tiết."""
    return int(math.floor(max(0, syllables) * rate + 1e-9))


# ---- chọn lần sinh ----

def retake_plan(seed: int | None, attempt: int, has_fallback: bool) -> tuple[int | None, bool]:
    """(seed, dùng mẫu dự phòng) của lần sinh thứ attempt (1 là lần đầu). Lần sinh lại đổi seed (seed + 1000 ×
    (attempt - 1)); có mẫu dự phòng (mẫu nhân vật đã làm sạch của câu dùng mẫu theo câu) thì lần 2, 4 dùng mẫu
    đó, lần 3 quay lại mẫu chính với seed mới."""
    if attempt <= 1:
        return seed, False
    base = seed if seed is not None else 0
    return base + VERIFY_SEED_STEP * (attempt - 1), has_fallback and attempt % 2 == 0


def best_index(cers: Sequence[float | None], too_long: Sequence[bool], fit_errors: Sequence[float],
               syllable_errors: Sequence[int | None] | None = None) -> int:
    """Lần sinh được giữ: ít âm tiết sai nhất (khi có syllable_errors), rồi CER thấp nhất (làm tròn 2 chữ
    số), hoà thì lần không tràn khe, rồi lần lệch thời lượng ít hơn, rồi lần sinh trước. Lần chưa chấm (None)
    xếp sau mọi lần đã chấm."""
    def key(i: int) -> tuple[float, float, bool, float, int]:
        cer = cers[i]
        syl = syllable_errors[i] if syllable_errors is not None else 0
        unscored = float("inf")
        return (unscored if cer is None or syl is None else float(syl),
                round(cer, 2) if cer is not None else unscored, bool(too_long[i]), abs(fit_errors[i]), i)

    return min(range(len(cers)), key=key)


def verify_block(verifier: Verifier, checks: Sequence[Check | None], seeds: Sequence[int | None],
                 fallbacks: Sequence[bool], kept: int,
                 changes: Sequence[Mapping[str, float]] | None = None) -> dict[str, Any] | None:
    """Khối seg.tts.verify của lần được giữ; None khi lần đó chưa được chấm."""
    check = checks[kept]
    if check is None:
        return None
    block: dict[str, Any] = {
        "ok": verifier.passed(check), "cer": round(check.cer, 4), "errors": check.errors,
        "syllable_errors": check.syllable_errors, "syllables": check.syllables,
        "asr_text": check.asr_text[:ASR_TEXT_MAX], "attempts": len(checks), "judge": verifier.name,
        "max_cer": verifier.cfg.max_cer,
    }
    if verifier.cfg.max_syllable_error_rate is not None:
        block["max_syllable_error_rate"] = verifier.cfg.max_syllable_error_rate
    if len(checks) > 1:
        block["tries"] = [{"seed": seeds[i], "cer": round(c.cer, 4) if c is not None else None,
                           "syllable_errors": c.syllable_errors if c is not None else None,
                           "fallback_ref": bool(fallbacks[i])} for i, c in enumerate(checks)]
        if changes is not None:
            for t, ch in zip(block["tries"], changes):
                if ch:
                    t["changes"] = dict(ch)
        block["kept"] = kept + 1
    return block


# ---- chấm lại job có sẵn (hiệu chỉnh ngưỡng) ----

def audit_jobs(job_dirs: Sequence[Path], judge: Judge, batch_size: int = 8) -> list[dict[str, Any]]:
    """Chép lại tts/*.wav của các job (chỉ đọc job.json), trả mỗi câu một dòng {job, id, cer, errors, vi,
    asr_text, duration, seconds}."""
    rows: list[dict[str, Any]] = []
    for jd in job_dirs:
        job = json.loads((Path(jd) / "job.json").read_text(encoding="utf-8"))
        items: list[tuple[Path, str, Mapping[str, Any]]] = []
        for seg in job.get("segments") or []:
            tts = seg.get("tts") if isinstance(seg, Mapping) else None
            if not isinstance(tts, Mapping) or not isinstance(seg.get("vi"), str) or not seg["vi"].strip():
                continue
            wav = Path(jd) / str(tts.get("audio") or "")
            if wav.is_file():
                items.append((wav, seg["vi"], seg))
        for start in range(0, len(items), batch_size):
            chunk = items[start:start + batch_size]
            t0 = time.monotonic()
            texts = judge.transcribe([JudgeItem(w, t) for w, t, _ in chunk])
            spent = (time.monotonic() - t0) / max(1, len(chunk))
            for (_wav, vi, seg), hyp in zip(chunk, texts):
                c = score(vi, hyp)
                rows.append({"job": Path(jd).name, "id": seg.get("id"), "cer": round(c.cer, 4),
                             "errors": c.errors, "ref_chars": c.ref_chars, "vi": vi, "asr_text": hyp,
                             "duration": (seg.get("tts") or {}).get("duration"), "seconds": round(spent, 3)})
    return rows


def main(argv: Sequence[str] | None = None) -> int:
    """python -m dubcore.tts.verify <job_dir>... [--judge phowhisper_small] [--model-path ...] [--device cpu]
    [--batch-size 8] [--json out.json]: chép lại giọng đã sinh, in phân bố CER và các câu CER cao nhất."""
    ap = argparse.ArgumentParser(prog="python -m dubcore.tts.verify", description=main.__doc__)
    ap.add_argument("job_dirs", nargs="+", type=Path)
    ap.add_argument("--judge", default="phowhisper_small", choices=sorted(JUDGES))
    ap.add_argument("--model-path", default=None)
    ap.add_argument("--device", default="cpu")
    ap.add_argument("--batch-size", type=int, default=8)
    ap.add_argument("--json", type=Path, default=None)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    cfg = VerifyConfig(enabled=True, judge=args.judge, model_path=args.model_path, device=args.device,
                       batch_size=args.batch_size)
    judge = create_judge(cfg)
    t0 = time.monotonic()
    judge.load()
    load_s = time.monotonic() - t0
    rows = audit_jobs(args.job_dirs, judge, args.batch_size)
    judge.unload()
    cers = sorted(r["cer"] for r in rows)
    summary: dict[str, Any] = {"judge": args.judge, "device": judge.device, "lines": len(rows),
                               "load_s": round(load_s, 2)}
    if cers:
        q = statistics.quantiles(cers, n=20, method="inclusive") if len(cers) > 1 else [cers[0]] * 19
        summary.update(mean=round(statistics.fmean(cers), 4), median=round(statistics.median(cers), 4),
                       p90=round(q[17], 4), p95=round(q[18], 4), max=cers[-1],
                       sec_per_line=round(statistics.fmean(r["seconds"] for r in rows), 3),
                       over={str(t): sum(c > t for c in cers) for t in (0.1, 0.2, 0.3, 0.4, 0.5)})
    print(json.dumps(summary, ensure_ascii=False))
    for r in sorted(rows, key=lambda r: -r["cer"])[:15]:
        print(f"{r['job']}#{r['id']}  CER {r['cer']:.3f}  vi: {r['vi']}\n    asr: {r['asr_text']}")
    if args.json is not None:
        args.json.write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=1),
                             encoding="utf-8")
    return 0


__all__ = [
    "ASR_TEXT_MAX", "Check", "JUDGES", "Judge", "JudgeItem", "VERIFY_SEED_STEP", "VerifyConfig",
    "VerifyStats", "Verifier", "audit_jobs", "best_index", "cer_text", "create_judge", "edit_distance",
    "retake_changes", "retake_plan", "score", "verify_block",
]


if __name__ == "__main__":
    sys.exit(main())
