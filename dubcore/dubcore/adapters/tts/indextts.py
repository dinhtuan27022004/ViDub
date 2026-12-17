"""Adapter IndexTTS (venv "indextts", mã IndexTTS commit d9e41aa): ba adapter của khâu tts.

- ``indextts2_vi``: IndexTTS2 tiếng Việt của cộng đồng (dinhthuan/index-tts-2-vietnamese),
  ``indextts.infer_v2``.
- ``indextts25_base``: IndexTTS 2.5 gốc (hàng 'vi' chưa huấn luyện, chỉ là mốc trước fine-tune),
  ``indextts.infer_v2_5``.
- ``indextts25_vi``: IndexTTS 2.5 do nhóm fine-tune tiếng Việt (data/models/indextts25_vi/ckpt_main),
  ``indextts.infer_v2_5``.

API đã đọc tại d9e41aa (bản cài trong .venvs/indextts):
  infer_v2.IndexTTS2(cfg_path, model_dir, use_fp16, device, use_cuda_kernel, use_deepspeed, use_accel,
      use_torch_compile, use_qwen_emo, aux_paths); infer(spk_audio_prompt, text, output_path, ...,
      interval_silence=200, max_text_tokens_per_segment=120, **generation_kwargs) với generation_kwargs
      do_sample, top_p, top_k, temperature, length_penalty, num_beams, repetition_penalty, max_mel_tokens.
      Văn bản đi qua TextTokenizer: TextNormalizer (WeTextProcessing tiếng Anh, đọc số thành chữ TIẾNG
      ANH) rồi tokenize_by_CJK_char đổi CHỮ HOA. bpe.model của dinhthuan có mảnh chữ thường tiếng Việt
      ('▁xin', '▁chào') nhưng GPT được huấn luyện trên chuỗi CHỮ HOA (phần lớn rơi về byte): đo bằng
      PhoWhisper, chữ hoa CER 9,7 %, chữ thường đọc vô nghĩa (CER > 100 %). Adapter giữ bước đổi chữ hoa
      của upstream, chỉ thay TextNormalizer tiếng Anh bằng normalize_vi (docs/adr/0731).
      Mã âm 50 Hz: target_lengths = code_lens × 1,72 khung mel 22050/256 Hz, nên 1 giây = 50,08 token.
  infer_v2_5.IndexTTS2(cfg_path, model_dir, use_bf16, device, ..., use_qwen_emo=False);
      infer(spk_audio_prompt, text, output_path, lang, ..., duration_factor=1.0, text_normalization=True,
      **generation_kwargs).
      lang 'vi': không chuẩn hoá, không đổi chữ thường, nên adapter tự gọi normalize_vi + lower (đúng
      front-end lúc chuẩn bị dữ liệu fine-tune) và truyền text_normalization=False. Codec 2.5 hạ mẫu ×2:
      mã âm 25 Hz (target_lengths = S_infer.shape[1] × 1,72 × duration_factor với S_infer 50 Hz),
      1 giây = 25,04 token.
      Module đặt os.environ['HF_HUB_CACHE'] = './checkpoints/hf_cache' lúc import: adapter trả lại giá trị cũ.
  gpt/model_v2.py: inference_speech tự dựng LogitsProcessorList rồi gọi inference_model.generate(...,
      logits_processor=...); generation_kwargs không chèn được processor (trùng tham số). Ô thời lượng của
      2.5 (nhánh campplus) là hai vector 0 (dòng 768); 2.0 dùng speed_emb(0) và speed_emb(1).

Điều khiển thời lượng (docs/spec/04-điều-khiển-thời-lượng-câu-nói.md, docs/adr/0730):
- Mức 1 SPEED: 2.5 truyền duration_factor = 1 / speed (0,5–2,0). 2.0 chỉ khi patch_duration_factor=true: bọc
  length_regulator của S2M để nhân ylens của phần câu sinh với duration_factor, giống dòng 829 của 2.5.
- Mức 2 TOKENS (forced_stop=true): bọc inference_model.generate của GPT (không sửa third_party) để thêm một
  LogitsProcessor chặn và ép stop_mel_token. Hai chế độ:
  * "vừa khe" (DurationController luôn dùng, docs/adr/0996): TTSRequest.target_duration là KHE, extra
    ``natural_estimate`` là ước lượng độ dài tự nhiên E. Chặn dừng trước 0,6 × E (mins); qua đó beam search
    của upstream tự dừng như sinh tự do (không ép dừng khi một beam muốn dừng: beam được chọn có thể đang giữa
    chữ), giữ độ dài tự nhiên, không kéo cho đầy khe; trần sinh (caps) = 2,2 × E + 1 s chỉ để chặn model nói
    lan man (không phụ thuộc khe: câu dài hơn khe × max_compress vẫn được nói hết rồi lấn sang sau ở khâu mix,
    cắt câu tệ hơn tràn khe); chỉ phần mã vượt khe mới bị S2M nén (hệ số khe / số mã, sàn 1 / max_compress;
    phần khe chưa dùng của đoạn trước cộng cho đoạn sau). Không bao giờ cắt câu vì ước lượng thấp. Chạm trần
    thì meta.capped = true (DurationController sinh lại một lần với seed khác).
    max_expand > 1 (docs/adr/1016): đoạn sinh ra ngắn hơn 80 % khe (model đọc nhanh hơn diễn viên) được S2M
    giãn tới 80 % khe, tối đa max_expand lần (meta.s2m_expand), cùng cơ chế nhân ylens như khi nén.
  * "đúng T" (gọi adapter trực tiếp, không có natural_estimate; bộ contract, bench): chặn stop trước T token,
    T = giây × tốc độ mã âm. overflow=truncate ép dừng đúng tại T; overflow=compress (mặc định, docs/adr/0733)
    cho model nói hết, tối đa T × max_compress token, rồi nhân ylens của length_regulator với T / số mã để S2M
    nén câu về đúng T; model đã muốn dừng trước T thì ép dừng ngay khi qua T.
  Câu nhiều đoạn (max_text_tokens_per_segment) chia khe, E và trần theo số token văn bản của từng đoạn, trừ
  khoảng lặng interval_silence giữa các đoạn. meta.s2m_speedup là mức nén S2M thật (DurationController tính
  vào ngân sách max_total_speedup).
- Mức 3 embedding thời lượng: chỉ IndexTTS 2.5 và chỉ khi thư mục checkpoint có duration_emb.pt (tensor
  [N, model_dim], hàng t là embedding của T = t token, do bước xuất checkpoint GĐ2 ghi). Khi đó vector đó được
  đặt vào ô thời lượng cuối của conds_latent (bọc prepare_gpt_inputs) và vẫn ép dừng tại T. Checkpoint chính
  hiện chưa có file này: capabilities.duration_embedding=False, yêu cầu mức 3 rơi về mức 2 (docs/adr/0732).
- NONE và SPEED có trần sinh (length_guard, docs/adr/0733): mỗi đoạn ép dừng ở (guard_base_s +
  guard_sec_per_syllable × số âm tiết) × tốc độ mã âm, vì câu rất ngắn ("Ừ.") có thể không bao giờ ra
  stop_mel_token và chạy tới max_mel_tokens. Trần gấp khoảng hai lần tốc độ nói đo được nên câu thường không
  chạm; chạm trần thì meta.guard_hit=True.

Module này không import torch hay indextts ở mức module (venv core đọc được capabilities).
"""

from __future__ import annotations

import logging
import math
import os
import random
import re
import sys
import unicodedata
from collections import deque
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, ClassVar, Mapping

import numpy as np

from dubcore.core.audio_utils import speech_bounds, write_wav
from dubcore.core.interfaces import (
    EMOTION_ALPHA_KEY,
    EMOTION_REF_KEY,
    EMOTION_VECTOR_KEY,
    GENERATION_KEY,
    AdapterBase,
    AdapterError,
    Stage,
    TTSCapabilities,
    TTSRequest,
    TTSResult,
    free_cuda,
)
from dubcore.core.interfaces import DurationControl as DC
from dubcore.core.registry import register
from dubcore.tts.vi_normalize import normalize_vi

log = logging.getLogger(__name__)

SAMPLE_RATE = 22_050                 # BigVGAN 22 kHz của cả 2.0 và 2.5
MEL_FPS = SAMPLE_RATE / 256          # khung mel S2M (hop 256)
MEL_PER_CODE = 1.72                  # target_lengths = số mã (50 Hz) × 1,72
TOKEN_RATE_V2 = MEL_FPS / MEL_PER_CODE          # 50,08 token/giây
TOKEN_RATE_V25 = MEL_FPS / (2 * MEL_PER_CODE)   # 25,04 token/giây (codec 2.5 hạ mẫu ×2)
MAX_REF_SECONDS = 15.0               # infer cắt mẫu giọng về 15 giây đầu
SPEED_RANGE = (0.5, 2.0)             # duration_factor 0,5–2,0 (README IndexTTS 2.5)
EDGE_KEEP_S = 0.2                    # lặng đầu, cuối tối đa adapter để lại trong file (hợp đồng: <= 0,3 s)
MIN_SEGMENT_TOKENS = 5               # mỗi đoạn ép dừng ít nhất 5 token (0,1–0,2 s)
DURATION_EMB_FILE = "duration_emb.pt"
AUX_FILES = ("hf_cache/w2v-bert-2.0/config.json", "hf_cache/w2v-bert-2.0/model.safetensors",
             "hf_cache/semantic_codec_model.safetensors", "hf_cache/campplus_cn_common.bin",
             "hf_cache/bigvgan/config.json", "hf_cache/bigvgan/bigvgan_generator.pt")
_WORD = re.compile(r"\w", re.UNICODE)
_WORD_RUN = re.compile(r"\w+", re.UNICODE)
_VOWELS = re.compile(r"[aeiouy]+")
GUARD_SEC_PER_SYLLABLE = 0.5         # trần sinh ở NONE/SPEED: khoảng 2 lần tốc độ nói đo được (0,24–0,27 s)
GUARD_BASE_S = 0.4                   # cộng thêm cho mỗi câu; "Ừ." có trần 0,9 s (hợp đồng: dưới 1,0 s)
# TTSRequest.extra: ước lượng độ dài tự nhiên (giây); có khoá này thì TOKENS chạy chế độ "vừa khe"
NATURAL_ESTIMATE_KEY = "natural_estimate"
EXPAND_BELOW = 0.8      # vừa khe: đoạn ngắn hơn 80 % khe mới được giãn (max_expand), giãn tới tối đa 80 % khe
MIN_STOP_RATIO = 0.6                 # chế độ vừa khe: chặn dừng trước 0,6 × ước lượng (docs/adr/0996)
FIT_GUARD_RATIO = 2.2                # trần sinh của chế độ vừa khe: 2,2 × ước lượng + 1 s
FIT_GUARD_S = 1.0


# ---- văn bản ----

def prepare_text(text: str, *, vi_normalize: bool = True, lowercase: bool = True) -> str:
    """Front-end văn bản tiếng Việt cho IndexTTS: NFC, normalize_vi (số, ngày, ký hiệu thành chữ), chữ
    thường nếu lowercase. Với 2.5 giống hệt lúc chuẩn bị dữ liệu fine-tune; 2.0 (dinhthuan) để
    lowercase=False vì tokenizer upstream tự đổi chữ hoa như lúc huấn luyện (docs/adr/0731). Hàm luỹ
    đẳng."""
    out = unicodedata.normalize("NFC", text).strip()
    if vi_normalize:
        out = normalize_vi(out)
    if lowercase:
        out = unicodedata.normalize("NFC", out.lower())
    return out


def count_syllables(text: str) -> int:
    """Số âm tiết đọc ra của câu đã qua front-end: mỗi từ đếm số cụm nguyên âm (bỏ dấu), ít nhất 1. Tiếng
    Việt mỗi từ một cụm; từ mượn tiếng Anh ("aerosmith" 3, "internet" 3) đếm gần đúng số âm tiết đọc ra; từ
    không có nguyên âm (viết tắt) đọc từng chữ cái."""
    total = 0
    for word in _WORD_RUN.findall(text):
        base = "".join(c for c in unicodedata.normalize("NFD", word.lower()) if not unicodedata.combining(c))
        base = base.replace("đ", "d")
        groups = len(_VOWELS.findall(base))
        total += groups or max(1, sum(c.isalpha() for c in base))
    return total


def token_rate(version: str) -> float:
    """Số token mã âm mỗi giây của phiên bản IndexTTS ("2.0" hoặc "2.5")."""
    if version == "2.0":
        return TOKEN_RATE_V2
    if version == "2.5":
        return TOKEN_RATE_V25
    raise AdapterError("INVALID_ADAPTER_PARAMS", f"không có IndexTTS {version}")


def allocate_tokens(seconds: float, rate: float, weights: list[int], interval_s: float,
                    min_tokens: int = MIN_SEGMENT_TOKENS) -> list[int]:
    """Chia T = (giây - lặng giữa các đoạn) × rate cho các đoạn theo trọng số (số token văn bản), làm tròn
    theo phần dư lớn nhất để tổng đúng bằng T; mỗi đoạn ít nhất min_tokens."""
    if seconds <= 0 or not weights:
        raise AdapterError("INVALID_TARGET_DURATION", f"target_duration={seconds}")
    n = len(weights)
    speech = max(seconds - interval_s * (n - 1), 0.0)
    total = max(n * min_tokens, int(round(speech * rate)))
    w = [max(1, int(x)) for x in weights]
    raw = [total * x / sum(w) for x in w]
    out = [max(min_tokens, int(math.floor(r))) for r in raw]
    rest = total - sum(out)
    order = sorted(range(n), key=lambda i: raw[i] - math.floor(raw[i]), reverse=True)
    i = 0
    while rest > 0:
        out[order[i % n]] += 1
        rest -= 1
        i += 1
    while rest < 0:  # min_tokens đẩy tổng vượt T: bớt ở đoạn dài nhất
        j = max(range(n), key=lambda k: out[k])
        if out[j] <= min_tokens:
            break
        out[j] -= 1
        rest += 1
    return out


def trim_edges(wav: np.ndarray, sr: int, keep_s: float = EDGE_KEEP_S, top_db: float = 40.0) -> np.ndarray:
    """Cắt lặng đầu và cuối dài hơn keep_s (giữ keep_s mỗi bên). File toàn lặng giữ nguyên."""
    if wav.size == 0 or not np.any(wav):
        return wav
    start, end = speech_bounds(wav, sr, top_db)
    keep = int(keep_s * sr)
    return wav[max(0, start - keep):min(wav.size, end + keep)]


def seed_everything(seed: int) -> None:
    """Cố định mọi nguồn ngẫu nhiên mà infer dùng (do_sample, use_random). Không tự import torch."""
    random.seed(seed)
    np.random.seed(seed % (2**32))
    torch = sys.modules.get("torch")
    if torch is not None:
        torch.manual_seed(seed)
        if torch.cuda.is_available():
            torch.cuda.manual_seed_all(seed)


# ---- trạng thái điều khiển của một lần infer ----

@dataclass
class _Plan:
    """Kế hoạch ép dừng và embedding thời lượng cho một lần infer (mỗi đoạn văn bản một T).

    Chế độ chặn trần (``guard=True``, dùng cho NONE và SPEED): T = 0 (không chặn dừng), chỉ ép dừng ở trần
    ``caps`` để câu rất ngắn không bị sinh lan man tới max_mel_tokens; không nén S2M (docs/adr/0733)."""

    tokens: deque[int] = field(default_factory=deque)
    caps: deque[int] = field(default_factory=deque)  # trần từng đoạn; rỗng thì trần = ceil(T × compress)
    mins: deque[int] = field(default_factory=deque)  # chặn dừng trước số token này; rỗng thì = T
    slots: deque[int] = field(default_factory=deque)  # chế độ vừa khe: số token của khe từng đoạn
    fit: bool = False                             # chế độ vừa khe (docs/adr/0996)
    carry: float = 0.0                            # vừa khe: phần khe chưa dùng của các đoạn trước (token)
    guard: bool = False                           # kế hoạch chỉ để chặn trần, không có T
    use_embedding: bool = False                   # mức 3: đặt embedding của T vào ô thời lượng
    compress: float = 1.0                         # > 1: cho sinh tới T × compress rồi S2M nén về T
    expand: float = 1.0                           # > 1 (vừa khe): đoạn ngắn hẳn khe được S2M giãn tới đây
    used: list[int] = field(default_factory=list)  # T đã áp cho từng đoạn
    natural: list[int | None] = field(default_factory=list)  # bước đầu tiên model muốn dừng
    generated: list[int] = field(default_factory=list)      # số token sinh ra của từng đoạn (kể cả stop)
    scales: list[float] = field(default_factory=list)       # hệ số S2M đã áp (T / số mã) của từng đoạn
    min_scale: float = 1.0                        # hệ số nhỏ nhất chưa làm tròn (s2m_speedup không vượt 1,3)
    capped: list[bool] = field(default_factory=list)        # đoạn bị ép dừng ở trần (model chưa tự dừng)
    mismatch: bool = False                        # số đoạn infer chia khác số đoạn adapter dự tính


@dataclass
class _Runtime:
    """Trạng thái dùng chung giữa adapter và các hàm bọc gắn vào model (một lần infer một kế hoạch)."""

    plan: _Plan | None = None
    duration_factor: float = 1.0                  # chỉ dùng cho bản vá tốc độ của 2.0
    segment_scales: deque[float] = field(default_factory=deque)  # hệ số nén S2M chờ áp, theo thứ tự đoạn
    pending_generated_part: bool = False          # vừa qua marker: lần length_regulator kế là câu sinh
    stop_token: int = 8193


def _forced_stop_processor(stop_token: int, prompt_len: int, n_tokens: int, cap: int | None = None, *,
                           early_stop: bool = False) -> Any:
    """LogitsProcessor ép dừng của mức 2.

    - Bước < n_tokens (T ở chế độ đúng T, mức chặn 0,6 × ước lượng ở chế độ vừa khe): chặn stop_mel_token.
    - Bước >= cap (mặc định = n_tokens): ép stop_mel_token.
    - Giữa hai mức, model tự dừng (beam search của upstream). Với early_stop (chế độ đúng T, nén), model đã
      muốn dừng ở một bước trước đó (kể cả trước n_tokens) thì ép dừng ngay khi hết chặn: không bị đẩy qua chỗ
      kết thúc rồi sinh tiếp âm vô nghĩa tới cap (docs/adr/0733).
    Khi ép dừng, stop được đẩy lên trên token tốt nhất của từng beam, các token khác giữ điểm hữu hạn (xem
    chú thích trong __call__). "Muốn dừng" là stop là argmax của một beam; bước đầu tiên đó (natural) được
    ghi lại để đo độ lệch so với độ dài tự nhiên."""
    import torch
    from transformers import LogitsProcessor

    limit = n_tokens if cap is None else max(n_tokens, int(cap))

    class ForcedStop(LogitsProcessor):  # type: ignore[misc]
        def __init__(self) -> None:
            self.natural: int | None = None

        def __call__(self, input_ids: torch.LongTensor, scores: torch.FloatTensor) -> torch.FloatTensor:
            step = int(input_ids.shape[1]) - prompt_len
            # Không dùng finfo.min: beam search cộng dồn điểm của beam qua các bước, finfo.min cộng thêm một
            # số âm bị tràn thành -inf và hàng toàn -inf cho ra NaN khi lấy mẫu (CUDA assert "probability
            # tensor contains inf/nan"). -1e9 đủ để loại token mà cộng nhiều bước vẫn hữu hạn.
            neg = max(torch.finfo(scores.dtype).min / 1e20, -1e9) if scores.dtype == torch.float32 else -1e4
            if step < limit and self.natural is None and bool((scores.argmax(dim=-1) == stop_token).any()):
                self.natural = step
            if step < n_tokens:
                scores[:, stop_token] = neg
            elif step >= limit or (early_stop and self.natural is not None):
                # Ép dừng bằng cách đẩy stop lên trên hẳn token tốt nhất của mỗi beam, KHÔNG xoá các token
                # khác: beam search cần đủ 2 x num_beams ứng viên hữu hạn; xoá hết thì các beam còn lại phải
                # đi tiếp bằng token rác (0, 1, 2...) và bước sau lấy mẫu ra NaN (CUDA assert "probability
                # tensor contains inf/nan"). Stop vẫn thắng tuyệt đối nên câu dừng đúng bước này.
                finite = torch.where(torch.isfinite(scores), scores, torch.full_like(scores, neg))
                scores[:, stop_token] = finite.max(dim=-1).values + 50.0
            return scores

    return ForcedStop()


def _code_length(seq: Any, prompt_len: int, stop_token: int) -> int:
    """Số mã âm của beam trả về (trước stop đầu tiên), giống cách infer tính code_lens."""
    codes = seq[0, prompt_len:]
    hits = (codes == stop_token).nonzero()
    return int(hits[0, 0]) if hits.numel() else int(codes.shape[0])


def _install_hooks(tts: Any, rt: _Runtime, *, patch_speed: bool, duration_emb: Any | None,
                   regulate: bool = False, marker: str = "gpt_layer") -> None:
    """Gắn các hàm bọc vào đối tượng IndexTTS2 đã nạp (không sửa mã third_party).

    - gpt.inference_model.generate: thêm LogitsProcessor ép dừng khi rt.plan có T cho đoạn này; chế độ nén
      ghi hệ số T / số mã vào rt.segment_scales.
    - gpt.prepare_gpt_inputs (chỉ khi có duration_emb): đặt embedding của T vào ô thời lượng cuối.
    - length_regulator của S2M (khi patch_speed hoặc regulate): lần gọi ngay sau ``marker`` (gpt_layer ở
      2.0, semantic_codec.decode ở 2.5, chỉ chạy cho câu sinh) nhân ylens với duration_factor (chỉ khi
      patch_speed, giống infer_v2_5.py:829) và hệ số nén của đoạn; lần gọi cho mẫu giọng giữ nguyên.
    """
    gpt = tts.gpt
    infer_model = gpt.inference_model
    orig_generate = infer_model.generate

    def generate(inputs: Any, *args: Any, **kwargs: Any) -> Any:
        plan = rt.plan
        if plan is None:
            return orig_generate(inputs, *args, **kwargs)
        if not plan.tokens:
            plan.mismatch = True  # infer chia nhiều đoạn hơn dự tính: đoạn thừa sinh tự do
            rt.segment_scales.append(1.0)
            return orig_generate(inputs, *args, **kwargs)
        n_tokens = plan.tokens.popleft()
        min_tokens = int(plan.mins.popleft()) if plan.mins else n_tokens
        slot = int(plan.slots.popleft()) if plan.slots else n_tokens
        if plan.caps:
            cap = max(min_tokens, int(plan.caps.popleft()))
        else:
            cap = max(min_tokens, int(math.floor(n_tokens * plan.compress + 1e-9)))
        prompt_len = int(inputs.shape[1])
        plan.used.append(min_tokens)
        # Ép dừng sớm chỉ ở chế độ đúng T khi nén (trần > T); truncate (trần = T), chế độ vừa khe và chặn trần
        # của NONE/SPEED giữ cách model tự dừng (docs/adr/0996).
        proc = _forced_stop_processor(rt.stop_token, prompt_len, min_tokens, cap,
                                      early_stop=not plan.guard and not plan.fit and cap > min_tokens)
        procs = kwargs.get("logits_processor")
        if procs is None:
            from transformers import LogitsProcessorList

            procs = LogitsProcessorList()
        procs.append(proc)
        kwargs["logits_processor"] = procs
        kwargs["max_length"] = prompt_len + cap + 1
        out = orig_generate(inputs, *args, **kwargs)
        plan.natural.append(proc.natural)
        seq = out if hasattr(out, "shape") else out.sequences
        plan.generated.append(int(seq.shape[1]) - prompt_len)
        codes = _code_length(seq, prompt_len, rt.stop_token)
        plan.capped.append(codes >= cap)
        scale = 1.0
        if plan.fit:
            # chỉ nén phần vượt khe (khe đoạn này + phần khe chưa dùng của các đoạn trước), sàn 1 / compress
            allowed = max(1.0, slot + plan.carry)
            if plan.compress > 1.0 and codes > allowed:
                scale = max(allowed / codes, 1.0 / plan.compress)
            elif plan.expand > 1.0 and 0 < codes < EXPAND_BELOW * allowed:
                # câu tự nhiên ngắn hẳn khe (model đọc nhanh): giãn nhẹ thay vì để giọng Việt dứt sớm
                scale = min(EXPAND_BELOW * allowed / codes, plan.expand)
            plan.carry = allowed - codes * scale
        elif not plan.guard and cap > n_tokens:
            scale = n_tokens / max(n_tokens, codes)
        plan.scales.append(round(scale, 4))
        plan.min_scale = min(plan.min_scale, scale)
        rt.segment_scales.append(scale)
        return out

    infer_model.generate = generate

    if duration_emb is not None:
        orig_prepare = gpt.prepare_gpt_inputs

        def prepare_gpt_inputs(conditional_latents: Any, text_inputs: Any, langs: Any = None) -> Any:
            plan = rt.plan
            if plan is not None and plan.use_embedding and plan.tokens:
                # T của đoạn sắp sinh (generate lấy T này ngay sau prepare_gpt_inputs)
                row = min(int(plan.tokens[0]), int(duration_emb.shape[0]) - 1)
                conditional_latents = conditional_latents.clone()
                conditional_latents[:, -1, :] = duration_emb[row].to(conditional_latents.device,
                                                                     conditional_latents.dtype)
            return orig_prepare(conditional_latents, text_inputs, langs)

        gpt.prepare_gpt_inputs = prepare_gpt_inputs

    if patch_speed or regulate:
        regulator = tts.s2mel.models["length_regulator"]
        orig_regulator = regulator.forward
        if marker == "gpt_layer":
            owner, attr = tts.s2mel.models["gpt_layer"], "forward"
        else:  # 2.5: semantic_codec.decode(codes) chỉ chạy cho câu sinh, ngay trước length_regulator
            owner, attr = tts.semantic_codec, "decode"
        orig_marker = getattr(owner, attr)

        def marker_call(*args: Any, **kwargs: Any) -> Any:
            rt.pending_generated_part = True
            return orig_marker(*args, **kwargs)

        def regulator_forward(x: Any, ylens: Any = None, *args: Any, **kwargs: Any) -> Any:
            if rt.pending_generated_part:
                rt.pending_generated_part = False
                factor = rt.duration_factor if patch_speed else 1.0
                if rt.segment_scales:
                    factor *= rt.segment_scales.popleft()
                if ylens is not None and abs(factor - 1.0) > 1e-6:
                    ylens = (ylens.float() * factor).round().long().clamp(min=1)
            return orig_regulator(x, ylens, *args, **kwargs)

        setattr(owner, attr, marker_call)
        regulator.forward = regulator_forward


# ---- adapter ----

class _IndexTTSBase(AdapterBase):
    """Phần chung của IndexTTS 2.0 và 2.5. Lớp con đặt VERSION và cách dựng, gọi model."""

    VERSION: ClassVar[str] = ""
    DEFAULT_LOWERCASE: ClassVar[bool] = True     # front-end lúc huấn luyện của checkpoint (docs/adr/0731)
    REGULATOR_MARKER: ClassVar[str] = "gpt_layer"  # chỉ chạy cho câu sinh, ngay trước length_regulator
    DEFAULT_VRAM_GB: ClassVar[float] = 8.0       # đỉnh NVML đo ở gpu12, làm tròn lên (docs/adr/0733)
    LICENSE: ClassVar[str] = "bilibili Model Use License (IndexTTS); chỉ dùng cho nghiên cứu"

    def __init__(self, model_dir: str, cfg_path: str | None = None, *, device: str | None = "cuda",
                 forced_stop: bool = True, vi_normalize: bool = True, lowercase: bool | None = None,
                 max_text_tokens_per_segment: int = 120, interval_silence: int = 200,
                 max_mel_tokens: int = 1500, do_sample: bool = True, top_p: float = 0.8, top_k: int = 30,
                 temperature: float = 0.8, num_beams: int = 3, repetition_penalty: float = 10.0,
                 length_penalty: float = 0.0, use_cuda_kernel: bool = False, use_qwen_emo: bool = False,
                 overflow: str | None = None, max_compress: float = 1.3, length_guard: bool = True,
                 guard_sec_per_syllable: float = GUARD_SEC_PER_SYLLABLE, guard_base_s: float = GUARD_BASE_S,
                 min_stop_ratio: float = MIN_STOP_RATIO, fit_guard_ratio: float = FIT_GUARD_RATIO,
                 fit_guard_s: float = FIT_GUARD_S, max_expand: float = 1.0,
                 vram_gb: float | None = None) -> None:
        self.model_dir = Path(model_dir)
        self.cfg_path = Path(cfg_path) if cfg_path else self.model_dir / "config.yaml"
        self.device = device
        self.forced_stop = bool(forced_stop)
        self.vi_normalize = bool(vi_normalize)
        self.lowercase = self.DEFAULT_LOWERCASE if lowercase is None else bool(lowercase)
        self.max_text_tokens_per_segment = int(max_text_tokens_per_segment)
        self.interval_silence = int(interval_silence)
        self.max_mel_tokens = int(max_mel_tokens)
        self.generation: dict[str, Any] = {
            "do_sample": bool(do_sample), "top_p": float(top_p), "top_k": int(top_k),
            "temperature": float(temperature), "num_beams": int(num_beams),
            "repetition_penalty": float(repetition_penalty), "length_penalty": float(length_penalty)}
        self.use_cuda_kernel = bool(use_cuda_kernel)
        self.use_qwen_emo = bool(use_qwen_emo)
        if not (self.max_text_tokens_per_segment >= 20 and 0 <= self.interval_silence <= 2000
                and self.max_mel_tokens >= 50 and 0 < float(top_p) <= 1 and int(top_k) >= 0
                and float(temperature) > 0 and int(num_beams) >= 1 and float(repetition_penalty) > 0):
            raise AdapterError("INVALID_ADAPTER_PARAMS", f"{type(self).__name__}: tham số sinh không hợp lệ")
        if device is not None and not (device == "cpu" or device.startswith("cuda")):
            raise AdapterError("INVALID_ADAPTER_PARAMS",
                               f"device {device!r} không hợp lệ (cuda, cuda:N, cpu)")
        # Mức 2 khi câu tự nhiên dài hơn T: "truncate" ép dừng đúng T (mất chữ cuối), "compress" cho model nói
        # hết (tối đa T × max_compress token) rồi nhân ylens của length_regulator (S2M) để nén về T. Cả 2.0
        # và 2.5 đều nén được vì hàm bọc chỉ đổi độ dài đích của S2M (docs/adr/0730, 0733).
        self.overflow = str(overflow) if overflow is not None else "compress"
        self.max_compress = float(max_compress)
        if self.overflow not in ("compress", "truncate") or not 1.0 <= self.max_compress <= 2.0:
            raise AdapterError("INVALID_ADAPTER_PARAMS",
                               f"overflow {overflow!r} (compress|truncate), "
                               f"max_compress {max_compress} (1–2)")
        # Chế độ vừa khe: đoạn sinh ra ngắn hơn EXPAND_BELOW × khe thì S2M giãn tới max_expand lần (1 là tắt),
        # để câu Việt đọc quá nhanh không dứt sớm hơn diễn viên (docs/adr/1016).
        self.max_expand = float(max_expand)
        if not 1.0 <= self.max_expand <= 1.5:
            raise AdapterError("INVALID_ADAPTER_PARAMS", f"max_expand {max_expand} (1–1,5)")
        # Trần sinh ở NONE/SPEED (docs/adr/0733): câu rất ngắn ("Ừ.") có thể không bao giờ ra stop_mel_token
        # và chạy tới max_mel_tokens (30 s âm vô nghĩa ở 2.0); ép dừng ở base + giây/âm tiết × số âm tiết.
        self.length_guard = bool(length_guard)
        self.guard_sec_per_syllable = float(guard_sec_per_syllable)
        self.guard_base_s = float(guard_base_s)
        if not (0.3 <= self.guard_sec_per_syllable <= 2.0 and 0.0 <= self.guard_base_s <= 5.0):
            raise AdapterError("INVALID_ADAPTER_PARAMS",
                               f"guard_sec_per_syllable {guard_sec_per_syllable} (0,3–2), "
                               f"guard_base_s {guard_base_s} (0–5)")
        # Chế độ vừa khe (docs/adr/0996): chặn dừng trước min_stop_ratio × ước lượng, trần fit_guard_ratio ×
        # ước lượng + fit_guard_s.
        self.min_stop_ratio = float(min_stop_ratio)
        self.fit_guard_ratio = float(fit_guard_ratio)
        self.fit_guard_s = float(fit_guard_s)
        if not (0.0 <= self.min_stop_ratio <= 1.0 and 1.3 <= self.fit_guard_ratio <= 5.0
                and 0.0 <= self.fit_guard_s <= 5.0):
            raise AdapterError("INVALID_ADAPTER_PARAMS",
                               f"min_stop_ratio {min_stop_ratio} (0–1), "
                               f"fit_guard_ratio {fit_guard_ratio} (1,3–5), fit_guard_s {fit_guard_s} (0–5)")
        self.vram_gb = float(vram_gb) if vram_gb is not None else self.DEFAULT_VRAM_GB
        self._tts: Any = None
        self._rt = _Runtime()
        self._ref_sigs: dict[str, tuple[int, int]] = {}
        self._duration_emb: Any = None
        self.capabilities = self._capabilities()

    # ---- capabilities ----

    def _controls(self) -> set[DC]:
        controls = {DC.NONE}
        if self.forced_stop:
            controls.add(DC.TOKENS)
        return controls

    def _speed_supported(self) -> bool:
        return False

    def _duration_embedding_declared(self) -> bool:
        return False

    def _capabilities(self) -> TTSCapabilities:
        controls = self._controls()
        if self._speed_supported():
            controls.add(DC.SPEED)
        on_gpu = self.device is None or self.device.startswith("cuda")
        return TTSCapabilities(
            languages=frozenset({"vi"}), sample_rate=SAMPLE_RATE,
            vram_gb=self.vram_gb if on_gpu else 0.0, vram_measured=self._vram_measured() and on_gpu,
            needs_gpu=on_gpu, license=self.LICENSE, notes=self._notes(),
            clone=True, clone_per_line=True, needs_ref_text=False,
            duration_controls=frozenset(controls),
            speed_range=SPEED_RANGE if DC.SPEED in controls else None,
            duration_embedding=self._duration_embedding_declared() and DC.TOKENS in controls,
            max_ref_seconds=MAX_REF_SECONDS, seed_deterministic=True, emotion_ref=True)

    def _vram_measured(self) -> bool:
        """vram_gb mặc định là số đo thật với đúng kiểu số thực đã đo (docs/adr/0733)."""
        return False

    def _notes(self) -> str:
        return ""

    # ---- vòng đời ----

    def load(self) -> None:
        if self._tts is None:
            self.wrap_load(self._load)

    def _check_files(self, extra: tuple[str, ...]) -> None:
        if not self.model_dir.is_dir():
            raise AdapterError("MODEL_LOAD_FAILED", f"{self.name}: không có thư mục model {self.model_dir}")
        if not self.cfg_path.is_file():
            raise AdapterError("MODEL_LOAD_FAILED", f"{self.name}: không có {self.cfg_path}")
        missing = [f for f in (*extra, *AUX_FILES) if not (self.model_dir / f).is_file()]
        if missing:
            # Không để IndexTTS tự tải từ mạng (HF_HUB_OFFLINE=1): model phụ phải có sẵn trong hf_cache.
            raise AdapterError("MODEL_LOAD_FAILED", f"{self.name}: thiếu {', '.join(missing)} trong "
                                                    f"{self.model_dir} (scripts/fetch_models.py)")

    def _resolved_device(self) -> str:
        import torch

        if self.device is None:
            return "cuda:0" if torch.cuda.is_available() else "cpu"
        if self.device.startswith("cuda") and not torch.cuda.is_available():
            raise AdapterError("MODEL_LOAD_FAILED", f"{self.name}: cần CUDA ({self.device}) mà không có GPU")
        return self.device

    def _load(self) -> None:
        self._tts = self._build()
        self._rt = _Runtime(stop_token=int(self._tts.stop_mel_token))
        _install_hooks(self._tts, self._rt, patch_speed=self._patch_speed(), duration_emb=self._duration_emb,
                       regulate=self.overflow == "compress", marker=self.REGULATOR_MARKER)
        self._ref_sigs.clear()

    def _build(self) -> Any:
        raise NotImplementedError

    def _patch_speed(self) -> bool:
        return False

    def unload(self) -> None:
        self._tts = None
        self._duration_emb = None
        self._rt = _Runtime()
        self._ref_sigs.clear()
        free_cuda()

    # ---- sinh ----

    def synthesize(self, req: TTSRequest) -> TTSResult:
        if self._tts is None:
            raise AdapterError("MODEL_NOT_LOADED", "gọi load() trước")
        if req.lang not in self.capabilities.languages:
            raise AdapterError("LANGUAGE_NOT_SUPPORTED", req.lang)
        if req.control not in self.capabilities.duration_controls:
            raise AdapterError("DURATION_CONTROL_UNSUPPORTED", req.control.value)
        ref = self._ref_path(req)
        emo, emo_alpha = self._emotion(req)
        text = prepare_text(req.text, vi_normalize=self.vi_normalize, lowercase=self.lowercase)
        if not _WORD.search(text):
            raise AdapterError("TTS_FAILED", f"không có chữ để đọc: {req.text[:60]!r}")

        speed = 1.0
        if req.control is DC.SPEED:
            lo, hi = self.capabilities.speed_range or SPEED_RANGE
            if not lo - 1e-9 <= req.speed <= hi + 1e-9:
                raise AdapterError("INVALID_DURATION_FACTOR", f"speed {req.speed} ngoài khoảng {lo}..{hi}")
            speed = float(req.speed)

        plan: _Plan | None = None
        meta: dict[str, Any] = {"adapter": self.name, "version": self.VERSION, "text": text[:200]}
        weights = self._segment_weights(text)
        meta["n_segments"] = len(weights)
        rate = token_rate(self.VERSION)
        if req.control is DC.TOKENS:
            if req.target_duration is None or req.target_duration <= 0:
                raise AdapterError("INVALID_TARGET_DURATION", str(req.target_duration))
            compress = self.max_compress if self.overflow == "compress" else 1.0
            estimate = req.extra.get(NATURAL_ESTIMATE_KEY) if req.extra else None
            if isinstance(estimate, (int, float)) and not isinstance(estimate, bool) and estimate > 0:
                plan = self._fit_plan(float(req.target_duration), float(estimate), rate, weights, compress)
                meta.update(fit="slot", tokens_estimate=sum(plan.tokens), tokens_min=sum(plan.mins),
                            tokens_cap=sum(plan.caps))
                tokens = list(plan.slots)
            else:
                tokens = allocate_tokens(float(req.target_duration), rate, weights,
                                         self.interval_silence / 1000)
                # trần làm tròn xuống: S2M không bao giờ nén quá max_compress (ngân sách tăng tốc 1,3)
                caps = [max(t, int(math.floor(t * compress + 1e-9))) for t in tokens]
                plan = _Plan(tokens=deque(tokens), caps=deque(caps), compress=compress)
            use_emb = bool(req.use_duration_embedding)
            plan.use_embedding = use_emb and self._duration_emb is not None
            meta.update(token_rate=round(rate, 3), tokens_target=sum(tokens), overflow=self.overflow,
                        duration_embedding=plan.use_embedding)
            if use_emb and not plan.use_embedding:
                meta["duration_level_fallback"] = 2  # checkpoint không có embedding thời lượng: mức 2
        elif self.length_guard:
            caps = [min(c, self.max_mel_tokens) for c in self._guard_tokens(text, weights, rate)]
            plan = _Plan(tokens=deque([0] * len(caps)), caps=deque(caps), guard=True)
            meta["guard_tokens"] = sum(caps)

        if req.seed is not None:
            seed_everything(int(req.seed))
        self._invalidate_stale_ref(ref)
        gen = dict(self.generation)
        overrides = self._generation_overrides(req)
        if overrides:
            # lần sinh lại sau khi nghe lại thấy đọc sai: đổi tham số lấy mẫu của riêng lần này
            # (docs/adr/1027)
            gen.update(overrides)
            meta["generation"] = dict(overrides)
        if emo is not None:
            # cảm xúc theo mẫu riêng (đoạn gốc của câu), âm sắc vẫn theo ref: upstream trộn vector cảm xúc
            # base(ref) + emo_alpha × (emo − base) và GPT chỉ dùng vector này (docs/adr/1020)
            self._invalidate_stale_ref(emo)
            gen["emo_audio_prompt"] = emo
            gen["emo_alpha"] = emo_alpha
            meta["emo_alpha"] = emo_alpha
        vector = self._emotion_vector(req)
        if vector is not None:
            # sắc thái theo vector 8 cảm xúc (upstream: emovec = Σ w·emo_matrix + (1 − Σw)·emovec của mẫu)
            gen["emo_vector"] = vector
            meta["emo_vector"] = vector
        gen["max_mel_tokens"] = self.max_mel_tokens
        if plan is not None:
            gen["max_mel_tokens"] = max(max(plan.caps) + 2, 8)
        self._rt.plan = plan
        self._rt.segment_scales.clear()
        self._rt.duration_factor = 1.0 / speed
        self._rt.pending_generated_part = False
        try:
            wav = self._infer(ref, text, speed, gen)
        finally:
            self._rt.plan = None
            self._rt.segment_scales.clear()
            self._rt.duration_factor = 1.0
            self._rt.pending_generated_part = False
        if plan is not None and plan.guard:
            meta.update(tokens_generated=sum(plan.generated), guard_hit=any(plan.capped),
                        segments_mismatch=plan.mismatch)
            if any(plan.capped):
                # model chưa tự dừng tới trần: phần cuối có thể là âm vô nghĩa (thường ở câu rất ngắn)
                log.warning("%s: ép dừng ở trần %s token cho %r", self.name, meta["guard_tokens"], text[:60])
        elif plan is not None:
            # s2m_speedup: mức nén lớn nhất S2M đã áp (1 / hệ số nhỏ nhất). Là số vô hướng nên khâu tts giữ
            # lại trong seg.tts.meta để soát ngân sách tăng tốc; danh sách s2m_scales thì không.
            meta.update(tokens_used=sum(plan.used), tokens_generated=sum(plan.generated),
                        natural_tokens=list(plan.natural), segments_mismatch=plan.mismatch,
                        s2m_scales=list(plan.scales), capped=any(plan.capped),
                        s2m_speedup=round(1.0 / plan.min_scale, 4) if plan.scales else 1.0,
                        s2m_expand=round(max(plan.scales), 4) if plan.scales and max(plan.scales) > 1.0
                        else 1.0)
            if any(plan.capped):
                log.warning("%s: model không tự dừng, ép dừng ở trần %s token cho %r", self.name,
                            meta.get("tokens_cap", sum(plan.used)), text[:60])

        if wav is None or wav.size == 0 or not np.any(wav):
            raise AdapterError("EMPTY_AUDIO", req.text[:60])
        raw_seconds = wav.size / SAMPLE_RATE
        wav = trim_edges(wav, SAMPLE_RATE)
        wav = np.clip(wav, -1.0, 1.0)
        write_wav(req.out_path, wav, SAMPLE_RATE)
        meta.update(raw_seconds=round(raw_seconds, 3), ref_lang=req.ref.lang if req.ref else None,
                    cross_lingual=bool(req.ref and req.ref.lang != req.lang))
        if req.control is DC.SPEED:
            meta["duration_factor_applied"] = round(1.0 / speed, 4)
        return TTSResult(
            wav_path=Path(req.out_path), duration=wav.size / SAMPLE_RATE, sample_rate=SAMPLE_RATE,
            control=req.control, speed=speed, target_duration=req.target_duration, seed=req.seed, meta=meta)

    def _ref_path(self, req: TTSRequest) -> str:
        if req.ref is None:
            raise AdapterError("TTS_FAILED", f"{self.name} cần mẫu giọng (refs/SPK_n.wav) để nhân bản giọng")
        path = Path(req.ref.wav_path)
        if not path.is_file():
            raise AdapterError("TTS_FAILED", f"không đọc được mẫu giọng {path}")
        return str(path.resolve())

    @staticmethod
    def _generation_overrides(req: TTSRequest) -> dict[str, Any]:
        """Tham số lấy mẫu riêng của lần sinh (TTSRequest.extra[GENERATION_KEY]): temperature (0–2],
        top_p (0–1], top_k (số nguyên >= 0). Khoá khác hay giá trị ngoài khoảng báo INVALID_ADAPTER_PARAMS."""
        raw = req.extra.get(GENERATION_KEY) if req.extra else None
        if not raw:
            return {}
        if not isinstance(raw, Mapping):
            raise AdapterError("INVALID_ADAPTER_PARAMS", f"{GENERATION_KEY} phải là object, có {raw!r}")
        out: dict[str, Any] = {}
        for key, value in raw.items():
            ok = not isinstance(value, bool) and isinstance(value, (int, float))
            if key == "temperature" and ok and 0.0 < float(value) <= 2.0:
                out[key] = float(value)
            elif key == "top_p" and ok and 0.0 < float(value) <= 1.0:
                out[key] = float(value)
            elif key == "top_k" and ok and float(value).is_integer() and value >= 0:
                out[key] = int(value)
            else:
                raise AdapterError("INVALID_ADAPTER_PARAMS",
                                   f"{GENERATION_KEY}.{key} = {value!r} không hợp lệ")
        return out

    @staticmethod
    def _emotion(req: TTSRequest) -> tuple[str | None, float]:
        """Mẫu cảm xúc (đường dẫn tuyệt đối) và alpha từ TTSRequest.extra; alpha 0 hay thiếu mẫu thì None."""
        raw = req.extra.get(EMOTION_REF_KEY) if req.extra else None
        if raw is None:
            return None, 1.0
        alpha = req.extra.get(EMOTION_ALPHA_KEY, 1.0)
        if isinstance(alpha, bool) or not isinstance(alpha, (int, float)) or not 0.0 <= float(alpha) <= 1.0:
            raise AdapterError("INVALID_ADAPTER_PARAMS", f"emotion_alpha {alpha!r} ngoài khoảng 0..1")
        path = Path(str(raw))
        if not path.is_file():
            raise AdapterError("TTS_FAILED", f"không đọc được mẫu cảm xúc {path}")
        if float(alpha) <= 0.0:
            return None, 1.0
        return str(path.resolve()), round(float(alpha), 4)

    def _emotion_vector(self, req: TTSRequest) -> list[float] | None:
        """Vector 8 cảm xúc từ TTSRequest.extra, đã áp hệ số lệch và trần tổng 0,8 của upstream."""
        raw = req.extra.get(EMOTION_VECTOR_KEY) if req.extra else None
        if raw is None:
            return None
        if (not isinstance(raw, (list, tuple)) or len(raw) != 8
                or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not 0.0 <= float(v) <= 1.0
                       for v in raw)):
            raise AdapterError("INVALID_ADAPTER_PARAMS",
                               f"{EMOTION_VECTOR_KEY} cần 8 số trong 0..1, có {raw!r}")
        if not any(float(v) > 0 for v in raw):
            return None
        return [round(float(v), 4) for v in self._tts.normalize_emo_vec([float(v) for v in raw])]

    def _invalidate_stale_ref(self, ref: str) -> None:
        """IndexTTS cache điều kiện giọng theo ĐƯỜNG DẪN mẫu. File bị ghi đè cùng tên (đổi giọng mẫu,
        lồng lại) thì xoá cache để không dùng giọng cũ."""
        st = os.stat(ref)
        sig = (st.st_size, st.st_mtime_ns)
        old = self._ref_sigs.get(ref)
        self._ref_sigs[ref] = sig
        if old is not None and old != sig:
            for attr in ("cache_spk_audio_prompt", "cache_emo_audio_prompt"):
                if getattr(self._tts, attr, None) == ref:
                    setattr(self._tts, attr, None)

    def _fit_plan(self, slot_s: float, estimate_s: float, rate: float, weights: list[int],
                  compress: float) -> _Plan:
        """Kế hoạch chế độ vừa khe (docs/adr/0996), mỗi đoạn văn bản: khe S, ước lượng E, mức chặn
        min_stop_ratio × E, trần fit_guard_ratio × E + fit_guard_s (chỉ chặn nói lan man, không phụ thuộc khe;
        truncate: min(S, trần đó)), trần ít nhất mức chặn + 1, không quá max_mel_tokens."""
        interval = self.interval_silence / 1000
        slots = allocate_tokens(slot_s, rate, weights, interval)
        est = allocate_tokens(estimate_s, rate, weights, interval)
        guard = allocate_tokens(self.fit_guard_ratio * estimate_s + self.fit_guard_s, rate, weights, 0.0)
        mins = [max(1, int(round(self.min_stop_ratio * e))) for e in est]
        caps = [max(m + 1, min(g if compress > 1.0 else min(s, g), self.max_mel_tokens))
                for s, g, m in zip(slots, guard, mins)]
        return _Plan(tokens=deque(min(s, e) for s, e in zip(slots, est)), caps=deque(caps), mins=deque(mins),
                     slots=deque(slots), fit=True, compress=compress, expand=self.max_expand)

    def _guard_tokens(self, text: str, weights: list[int], rate: float) -> list[int]:
        """Trần token của từng đoạn ở NONE/SPEED: (base + giây/âm tiết × số âm tiết) × tốc độ mã âm, chia
        theo số token văn bản của đoạn. SPEED đổi độ dài ở S2M, không đổi số mã GPT, nên trần không phụ
        thuộc speed."""
        seconds = self.guard_base_s + self.guard_sec_per_syllable * count_syllables(text)
        return allocate_tokens(seconds, rate, weights, 0.0)

    def _segment_weights(self, text: str) -> list[int]:
        """Số token văn bản của từng đoạn mà infer sẽ chia (để chia T cho từng đoạn)."""
        raise NotImplementedError

    def _infer(self, ref: str, text: str, speed: float, gen: dict[str, Any]) -> np.ndarray | None:
        raise NotImplementedError

    @staticmethod
    def _to_float(result: Any) -> np.ndarray | None:
        """(sr, int16 [N, 1]) của infer(output_path=None) -> float32 mono [-1, 1]."""
        if result is None:
            return None
        sr, data = result
        if int(sr) != SAMPLE_RATE:
            raise AdapterError("TTS_FAILED", f"IndexTTS trả sample rate {sr}, cần {SAMPLE_RATE}")
        arr = np.asarray(data)
        if arr.ndim == 2:
            arr = arr[:, 0] if arr.shape[1] <= arr.shape[0] else arr[0]
        return arr.astype(np.float32) / 32768.0


@register(Stage.TTS, "indextts2_vi", venv="indextts")
class IndexTTS2Vi(_IndexTTSBase):
    """IndexTTS2 tiếng Việt của cộng đồng (dinhthuan/index-tts-2-vietnamese) trên infer_v2 upstream."""

    VERSION = "2.0"
    DEFAULT_LOWERCASE = False   # GPT dinhthuan học trên chữ hoa của tokenize_by_CJK_char
    DEFAULT_VRAM_GB = 6.5       # đỉnh NVML 6,1 GB (fp16, 12 câu, gpu12)
    LICENSE = ("Model card Apache-2.0, bản phái sinh IndexTTS-2 nên theo bilibili Model Use License; "
               "chỉ dùng cho nghiên cứu")

    def __init__(self, model_dir: str, cfg_path: str | None = None, *, use_fp16: bool = True,
                 patch_duration_factor: bool = False, **kwargs: Any) -> None:
        self.use_fp16 = bool(use_fp16)
        self.patch_duration_factor = bool(patch_duration_factor)
        super().__init__(model_dir, cfg_path, **kwargs)

    def _speed_supported(self) -> bool:
        return self.patch_duration_factor

    def _vram_measured(self) -> bool:
        return self.use_fp16 and self.vram_gb == self.DEFAULT_VRAM_GB

    def _patch_speed(self) -> bool:
        return self.patch_duration_factor

    def _notes(self) -> str:
        return ("IndexTTS2 dinhthuan trên infer_v2 d9e41aa, fp16, không nạp Qwen cảm xúc. Văn bản: "
                "normalize_vi thay TextNormalizer tiếng Anh, giữ bước đổi chữ hoa của upstream (giống lúc "
                "huấn luyện checkpoint). Mức 2: chặn dừng trước T = giây × 50,08 token; câu dài hơn T "
                "được nói hết rồi S2M nén về T (overflow=compress, tối đa max_compress). SPEED chỉ khi "
                "patch_duration_factor.")

    def _build(self) -> Any:
        self._check_files(("gpt.pth", "s2mel.pth", "bpe.model", "wav2vec2bert_stats.pt", "feat1.pt",
                           "feat2.pt"))
        device = self._resolved_device()
        from indextts.infer_v2 import IndexTTS2
        from indextts.utils.front import TextTokenizer

        cache = self.model_dir / "hf_cache"
        aux = {"w2v_bert": str(cache / "w2v-bert-2.0"),
               "semantic_codec": str(cache / "semantic_codec_model.safetensors"),
               "campplus": str(cache / "campplus_cn_common.bin"),
               "bigvgan": str(cache / "bigvgan")}
        tts = IndexTTS2(cfg_path=str(self.cfg_path), model_dir=str(self.model_dir), use_fp16=self.use_fp16,
                        device=device, use_cuda_kernel=self.use_cuda_kernel, use_deepspeed=False,
                        use_accel=False, use_torch_compile=False, use_qwen_emo=self.use_qwen_emo,
                        aux_paths=aux)
        # Bỏ TextNormalizer tiếng Anh (đọc số thành chữ tiếng Anh): văn bản đã qua normalize_vi. Giữ
        # tokenize_by_CJK_char (đổi chữ hoa) vì GPT dinhthuan học trên chuỗi đó; lowercase=true chỉ để đo.
        plain = TextTokenizer(tts.bpe_path, normalizer=None)
        if self.lowercase:
            plain.pre_tokenizers = []
        tts.tokenizer = plain
        return tts

    def _segment_weights(self, text: str) -> list[int]:
        tok = self._tts.tokenizer
        segments = tok.split_segments(tok.tokenize(text), self.max_text_tokens_per_segment)
        return [len(s) for s in segments] or [1]

    def _infer(self, ref: str, text: str, speed: float, gen: dict[str, Any]) -> np.ndarray | None:
        import torch

        with torch.no_grad():
            result = self._tts.infer(spk_audio_prompt=ref, text=text, output_path=None, verbose=False,
                                     interval_silence=self.interval_silence,
                                     max_text_tokens_per_segment=self.max_text_tokens_per_segment, **gen)
        return self._to_float(result)


class _IndexTTS25(_IndexTTSBase):
    """IndexTTS 2.5 (infer_v2_5): SPEED qua duration_factor, lang='vi', text_normalization=False."""

    VERSION = "2.5"
    REGULATOR_MARKER = "semantic_codec"   # S_infer = semantic_codec.decode(codes), rồi length_regulator
    DEFAULT_VRAM_GB = 8.0                 # đỉnh NVML 7,6 GB (fp32, 12 câu, gpu12)

    def __init__(self, model_dir: str, cfg_path: str | None = None, *, use_bf16: bool = False,
                 text_normalization: bool = False, duration_embedding: bool = False, lang: str = "vi",
                 **kwargs: Any) -> None:
        self.use_bf16 = bool(use_bf16)
        self.text_normalization = bool(text_normalization)
        self.duration_embedding = bool(duration_embedding)
        self.lang = str(lang)
        if self.lang != "vi":
            raise AdapterError("INVALID_ADAPTER_PARAMS", f"lang {lang!r}: adapter chỉ đọc tiếng Việt ('vi')")
        if self.duration_embedding and not kwargs.get("forced_stop", True):
            raise AdapterError("INVALID_ADAPTER_PARAMS",
                               "duration_embedding cần forced_stop=true (mức 3 kèm TOKENS)")
        super().__init__(model_dir, cfg_path, **kwargs)

    def _speed_supported(self) -> bool:
        return True

    def _duration_embedding_declared(self) -> bool:
        return self.duration_embedding

    def _vram_measured(self) -> bool:
        return not self.use_bf16 and self.vram_gb == self.DEFAULT_VRAM_GB

    def _notes(self) -> str:
        return ("IndexTTS 2.5 trên infer_v2_5 d9e41aa, lang 'vi', văn bản normalize_vi + chữ thường, "
                "text_normalization=False. SPEED: duration_factor = 1 / speed (0,5–2,0) ở S2M. Mức 2: chặn "
                "dừng trước T = giây × 25,04 token; câu dài hơn T được nói hết rồi S2M nén về T "
                "(overflow=compress, tối đa max_compress). Mức 3 chỉ khi checkpoint có duration_emb.pt.")

    def _build(self) -> Any:
        self._check_files(("gpt.pth", "s2mel.pth", "codec.pth", "multilingual_zh_ja_yue_char_del.tiktoken",
                           "wav2vec2bert_stats.pt", "feat1.pt", "feat2.pt"))
        device = self._resolved_device()
        emb_path = self.model_dir / DURATION_EMB_FILE
        if self.duration_embedding and not emb_path.is_file():
            log.warning("%s: checkpoint %s không có %s, mức 3 hạ về mức 2", self.name, self.model_dir,
                        DURATION_EMB_FILE)
            self.capabilities = replace(self.capabilities, duration_embedding=False)
        old_cache = os.environ.get("HF_HUB_CACHE")
        try:
            from indextts.infer_v2_5 import IndexTTS2
        finally:  # infer_v2_5 tự đặt HF_HUB_CACHE=./checkpoints/hf_cache lúc import
            if old_cache is None:
                os.environ.pop("HF_HUB_CACHE", None)
            else:
                os.environ["HF_HUB_CACHE"] = old_cache
        tts = IndexTTS2(cfg_path=str(self.cfg_path), model_dir=str(self.model_dir), use_bf16=self.use_bf16,
                        device=device, use_cuda_kernel=self.use_cuda_kernel, use_deepspeed=False,
                        use_accel=False, use_torch_compile=False, use_qwen_emo=self.use_qwen_emo)
        if self.duration_embedding and emb_path.is_file():
            import torch

            emb = torch.load(str(emb_path), map_location="cpu")
            emb = emb.get("weight", emb) if isinstance(emb, dict) else emb
            dim = int(tts.gpt.model_dim) if hasattr(tts.gpt, "model_dim") else int(emb.shape[-1])
            if emb.ndim != 2 or int(emb.shape[1]) != dim:
                raise AdapterError("MODEL_LOAD_FAILED",
                                   f"{emb_path}: cần tensor [N, {dim}], có {tuple(emb.shape)}")
            self._duration_emb = emb.to(tts.device)
        return tts

    def _segment_weights(self, text: str) -> list[int]:
        tts = self._tts
        if getattr(tts, "low_vram", False) and len(text) > 40:
            # GPU dưới 10 GB: infer tự tách câu theo dấu câu thành cụm <= 40 ký tự rồi sinh từng cụm (mỗi cụm
            # lại chia đoạn theo token); thứ tự các lần generate vẫn là cụm 1 đoạn 1, cụm 1 đoạn 2, ...
            out: list[int] = []
            for chunk in tts.split_text_by_punctuation(text, max_chars=40):
                out.extend(self._chunk_weights(chunk))
            return out or [1]
        return self._chunk_weights(text)

    def _chunk_weights(self, text: str) -> list[int]:
        """Giống infer_generator của 2.5 (dòng 694-720): làm sạch ký tự, chú âm, tách đoạn theo token."""
        from indextts.infer_v2_5 import apply_pronunciation_annotations

        tts = self._tts
        prefix = f"<|{self.lang}|> "
        tp = tts.text_process
        t = tp.clean_pattern.sub(lambda x: tp.char_rep_map[x.group()], text)
        t = apply_pronunciation_annotations(t)
        t = re.sub(r"<\|([^|]+)\|>", lambda m: f"<|{m.group(1).upper()}|>", t)
        segments = tts.split_text_by_tokens(t, self.max_text_tokens_per_segment, prefix)
        return [len(tts.tokenizer.encode(prefix + s, allowed_special="all")) for s in segments] or [1]

    def _infer(self, ref: str, text: str, speed: float, gen: dict[str, Any]) -> np.ndarray | None:
        import torch

        with torch.no_grad():
            result = self._tts.infer(spk_audio_prompt=ref, text=text, output_path=None, lang=self.lang,
                                     verbose=False, interval_silence=self.interval_silence,
                                     max_text_tokens_per_segment=self.max_text_tokens_per_segment,
                                     duration_factor=1.0 / speed, text_normalization=self.text_normalization,
                                     **gen)
        return self._to_float(result)


@register(Stage.TTS, "indextts25_base", venv="indextts")
class IndexTTS25Base(_IndexTTS25):
    """IndexTTS 2.5 gốc: hàng 'vi' chưa huấn luyện, chỉ là mốc đo trước fine-tune, không dùng cho job thật."""

    LICENSE = "bilibili Model Use License; chỉ dùng để đo trong nghiên cứu"


@register(Stage.TTS, "indextts25_vi", venv="indextts")
class IndexTTS25Vi(_IndexTTS25):
    """IndexTTS 2.5 tiếng Việt do nhóm fine-tune (GPT + hàng lang_embedding 'vi'; S2M, BigVGAN giữ nguyên)."""

    LICENSE = ("Bản phái sinh theo bilibili Model Use License (kèm giấy phép gốc và miễn trừ khi phát hành); "
               "dữ liệu viVoice, PhoAudiobook chỉ phi thương mại")


__all__ = ["IndexTTS2Vi", "IndexTTS25Base", "IndexTTS25Vi", "allocate_tokens", "prepare_text", "token_rate",
           "trim_edges", "TOKEN_RATE_V2", "TOKEN_RATE_V25"]
