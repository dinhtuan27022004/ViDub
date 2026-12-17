"""Đoán giới tính theo giọng bằng model phân loại (ECAPA-TDNN), thay cho cao độ ở chỗ cao độ hay sai.

    clf = GenderClassifier(model_dir, device); clf.load()
    clf.female_probs([wav 16 kHz, ...]) -> [xác suất giọng nữ 0..1, ...]
    gender_from_prob(p)                  -> "female" | "male" | None (vùng không chắc)
    speaker_genders(clf, vocals, segments) -> {nhãn: "female" | "male" | None} gộp các câu theo thời lượng

Cao độ trung vị (speaker_embed.f0_median) sai khi nhân vật hét hay quát: giọng nam lên 250-370 Hz nên bị tính
là nữ (job_mf0ecd1r: hai người đàn ông cãi nhau thành ba "người phụ nữ", bản dịch xưng "cô"). Model phân loại
nhìn cả phổ giọng (độ dài thanh quản, âm sắc) nên ít bị cao độ lôi đi.

Model: JaesungHuh/voice-gender-classifier (giấy phép MIT, huấn luyện trên VoxCeleb2), một file
model.safetensors 62 MB ở ${DUB_DATA_DIR}/models/voice-gender-classifier. Kiến trúc chép từ model.py của repo
github.com/JaesungHuh/voice-gender-classifier (MIT, dựa trên github.com/TaoRuijie/ECAPA-TDNN); lớp 0 là nam,
lớp 1 là nữ. Không import torch ở mức module: venv không có torch (profile dev) thì không dùng được model và
nơi gọi quay về cao độ.
"""

from __future__ import annotations

import logging
import math
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import numpy as np

log = logging.getLogger(__name__)

SR = 16_000
MAX_S = 10.0            # cắt đoạn dài: đủ để nhận giới tính, đỡ tốn bộ nhớ
FEMALE_MIN = 0.7        # p(nữ) >= 0.7 là nữ, <= 0.3 là nam, ở giữa là không chắc
MALE_MAX = 0.3
SPEAKER_MIN_S = 0.8     # nhân vật cần ít nhất chừng này giây có xác suất mới kết luận
WEIGHT_CAP_S = 4.0      # một câu dài không lấn át cả nhân vật


def gender_from_prob(p: float | None, female_min: float = FEMALE_MIN,
                     male_max: float = MALE_MAX) -> str | None:
    if p is None or math.isnan(p):
        return None
    if p >= female_min:
        return "female"
    if p <= male_max:
        return "male"
    return None


def _logit(p: float) -> float:
    p = min(max(p, 1e-4), 1 - 1e-4)
    return math.log(p / (1 - p))


def pooled_prob(items: Iterable[tuple[float, float]]) -> float | None:
    """Gộp các (p_nữ, thời lượng) thành một xác suất: trung bình log-odds có trọng số thời lượng (cắt ở
    WEIGHT_CAP_S); tổng thời lượng dưới SPEAKER_MIN_S thì None."""
    num = 0.0
    den = 0.0
    total = 0.0
    for p, dur in items:
        if p is None or dur <= 0 or math.isnan(p):
            continue
        w = min(dur, WEIGHT_CAP_S)
        num += w * _logit(p)
        den += w
        total += dur
    if den <= 0 or total < SPEAKER_MIN_S:
        return None
    return 1.0 / (1.0 + math.exp(-num / den))


def speaker_genders(clf: "GenderClassifier", vocals: str | Path,
                    segments: Iterable[Mapping[str, Any]]) -> dict[str, str | None]:
    """Giới tính từng nhân vật: p(nữ) của từng câu (đủ EMBED_MIN_S, bỏ câu giữ tiếng gốc vì là tiếng cười,
    tiếng hét không lời) gộp theo pooled_prob. Nhân vật không đủ chứng cứ hay ở vùng không chắc là None."""
    from dubcore.audio.levels import read_span
    from dubcore.audio.speaker_embed import EMBED_MIN_S, _resample

    groups: dict[str, list[tuple[float, float]]] = {}
    spans: list[tuple[str, float, np.ndarray]] = []
    for seg in segments:
        lab = seg.get("speaker")
        start, end = float(seg.get("start") or 0.0), float(seg.get("end") or 0.0)
        if not lab or seg.get("keep_original") or end - start < EMBED_MIN_S:
            continue
        x, sr = read_span(Path(vocals), start, min(end, start + MAX_S))
        w = _resample(x, sr)
        if w.size >= int(EMBED_MIN_S * SR):
            spans.append((str(lab), end - start, w))
    probs = clf.female_probs([w for _, _, w in spans]) if spans else []
    for (lab, dur, _), p in zip(spans, probs):
        groups.setdefault(lab, []).append((p, dur))
    return {lab: gender_from_prob(pooled_prob(items)) for lab, items in groups.items()}


def _build_model(c: int = 1024) -> Any:
    import torch
    import torch.nn as nn
    import torch.nn.functional as F

    class SEModule(nn.Module):
        def __init__(self, channels: int, bottleneck: int = 128) -> None:
            super().__init__()
            self.se = nn.Sequential(nn.AdaptiveAvgPool1d(1), nn.Conv1d(channels, bottleneck, kernel_size=1),
                                    nn.ReLU(), nn.Conv1d(bottleneck, channels, kernel_size=1), nn.Sigmoid())

        def forward(self, x: Any) -> Any:
            return x * self.se(x)

    class Bottle2neck(nn.Module):
        def __init__(self, planes: int, kernel_size: int, dilation: int, scale: int = 8) -> None:
            super().__init__()
            width = planes // scale
            self.conv1 = nn.Conv1d(planes, width * scale, kernel_size=1)
            self.bn1 = nn.BatchNorm1d(width * scale)
            self.nums = scale - 1
            pad = (kernel_size // 2) * dilation
            self.convs = nn.ModuleList(nn.Conv1d(width, width, kernel_size=kernel_size, dilation=dilation,
                                                 padding=pad) for _ in range(self.nums))
            self.bns = nn.ModuleList(nn.BatchNorm1d(width) for _ in range(self.nums))
            self.conv3 = nn.Conv1d(width * scale, planes, kernel_size=1)
            self.bn3 = nn.BatchNorm1d(planes)
            self.relu = nn.ReLU()
            self.width = width
            self.se = SEModule(planes)

        def forward(self, x: Any) -> Any:
            out = self.bn1(self.relu(self.conv1(x)))
            spx = torch.split(out, self.width, 1)
            parts = []
            sp = spx[0]
            for i in range(self.nums):
                sp = spx[i] if i == 0 else sp + spx[i]
                sp = self.bns[i](self.relu(self.convs[i](sp)))
                parts.append(sp)
            parts.append(spx[self.nums])
            out = self.bn3(self.relu(self.conv3(torch.cat(parts, 1))))
            return self.se(out) + x

    class EcapaGender(nn.Module):
        def __init__(self) -> None:
            super().__init__()
            import torchaudio

            self.fbank = torchaudio.transforms.MelSpectrogram(
                sample_rate=SR, n_fft=512, win_length=400, hop_length=160, f_min=20, f_max=7600,
                window_fn=torch.hamming_window, n_mels=80)
            self.register_buffer("pre", torch.tensor([-0.97, 1.0]).view(1, 1, 2), persistent=False)
            self.conv1 = nn.Conv1d(80, c, kernel_size=5, stride=1, padding=2)
            self.relu = nn.ReLU()
            self.bn1 = nn.BatchNorm1d(c)
            self.layer1 = Bottle2neck(c, 3, 2)
            self.layer2 = Bottle2neck(c, 3, 3)
            self.layer3 = Bottle2neck(c, 3, 4)
            self.layer4 = nn.Conv1d(3 * c, 1536, kernel_size=1)
            self.attention = nn.Sequential(nn.Conv1d(4608, 256, kernel_size=1), nn.ReLU(),
                                           nn.BatchNorm1d(256), nn.Tanh(),
                                           nn.Conv1d(256, 1536, kernel_size=1), nn.Softmax(dim=2))
            self.bn5 = nn.BatchNorm1d(3072)
            self.fc6 = nn.Linear(3072, 192)
            self.bn6 = nn.BatchNorm1d(192)
            self.fc7 = nn.Linear(192, 2)

        def forward(self, wav: Any) -> Any:
            x = F.conv1d(F.pad(wav.unsqueeze(1), (1, 0), "reflect"), self.pre).squeeze(1)
            x = (self.fbank(x) + 1e-6).log()
            x = x - x.mean(dim=-1, keepdim=True)
            x = self.bn1(self.relu(self.conv1(x)))
            x1 = self.layer1(x)
            x2 = self.layer2(x + x1)
            x3 = self.layer3(x + x1 + x2)
            x = self.relu(self.layer4(torch.cat((x1, x2, x3), dim=1)))
            t = x.size(-1)
            mean = x.mean(dim=2, keepdim=True).repeat(1, 1, t)
            std = torch.sqrt(x.var(dim=2, keepdim=True).clamp(min=1e-4)).repeat(1, 1, t)
            w = self.attention(torch.cat((x, mean, std), dim=1))
            mu = torch.sum(x * w, dim=2)
            sg = torch.sqrt((torch.sum(x * x * w, dim=2) - mu * mu).clamp(min=1e-4))
            x = self.bn6(self.fc6(self.bn5(torch.cat((mu, sg), 1))))
            return self.fc7(self.relu(x))

    return EcapaGender()


class GenderClassifier:
    """Phân loại nam/nữ theo giọng. device "auto": cuda khi có, không thì cpu."""

    def __init__(self, model_dir: str | Path, device: str = "auto") -> None:
        self.model_dir = Path(model_dir)
        self.device = device
        self._model: Any = None
        self._torch: Any = None

    def load(self) -> None:
        import torch
        from safetensors.torch import load_file

        dev = self.device
        if dev == "auto":
            dev = "cuda" if torch.cuda.is_available() else "cpu"
        model = _build_model()
        state = load_file(str(self.model_dir / "model.safetensors"))
        res = model.load_state_dict(state, strict=False)   # fbank (cửa sổ, bộ lọc mel) không có trong file
        missing = [k for k in res.missing_keys if not k.startswith("fbank.")]
        if missing or res.unexpected_keys:
            raise RuntimeError(f"model giới tính không khớp kiến trúc: thiếu {missing[:5]}, "
                               f"thừa {list(res.unexpected_keys)[:5]}")
        self._torch = torch
        self._model = model.to(dev).eval()
        self.device = dev

    def unload(self) -> None:
        self._model = None
        if self._torch is not None and self.device == "cuda":
            self._torch.cuda.empty_cache()

    def female_probs(self, waves: Sequence[np.ndarray]) -> list[float]:
        """Xác suất giọng nữ của từng đoạn 16 kHz (từng đoạn một, không đệm: ECAPA chuẩn hoá theo thời gian
        nên đệm số 0 làm lệch kết quả)."""
        torch = self._torch
        out: list[float] = []
        for w in waves:
            w = np.asarray(w, dtype=np.float32)[: int(MAX_S * SR)]
            x = torch.from_numpy(np.ascontiguousarray(w)).unsqueeze(0).to(self.device)
            with torch.inference_mode():
                logits = self._model(x)
            out.append(float(torch.softmax(logits.float(), dim=-1)[0, 1].cpu()))
        return out


__all__ = ["GenderClassifier", "gender_from_prob", "pooled_prob", "speaker_genders"]
