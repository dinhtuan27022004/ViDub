"""Adapter asr.faster_whisper: chép lời tiếng Anh và tiếng Trung bằng Whisper (bản CTranslate2 của SYSTRAN),
chạy trong venv "speech" chung với whisperx_align và pyannote.

API đọc ngày 11/10/2026 trong wheel faster-whisper 1.2.1 (faster_whisper/transcribe.py) của venv speech:
  WhisperModel(model_size_or_path, device="auto", device_index=0, compute_type="default", cpu_threads=0, ...)
      đường dẫn thư mục cục bộ (model.bin, config.json, tokenizer.json) thì không gọi mạng; chuỗi không phải
      thư mục bị hiểu là tên model và tải từ HF, nên adapter tự kiểm thư mục trước.
  BatchedInferencePipeline(model).transcribe(audio, language=None, beam_size=5, word_timestamps=False,
      vad_filter=True, batch_size=8, without_timestamps=True, language_detection_segments=1,
      language_detection_threshold=0.5, ...) -> (generator Segment, TranscriptionInfo)
      * Nhận ngôn ngữ chạy NGAY trong transcribe() (trước khi duyệt generator) trên đặc trưng của các vùng
        có tiếng sau VAD: info.language, info.language_probability.
      * VAD Silero gom vùng có tiếng thành khối tối đa 30 s; without_timestamps=True thì mỗi khối ra MỘT câu
        (có thể gồm nhiều câu nói), nên adapter đặt without_timestamps=False để Whisper tự chia câu theo
        token mốc thời gian (docs/adr/0702).
      * avg_logprob và no_speech_prob tính cho cả khối (mọi câu trong khối cùng giá trị); words có
        probability riêng từng từ. Ngưỡng no_speech/log_prob không được áp ở chế độ theo lô (mục "Unused
        Arguments"), adapter tự lọc câu ảo giác theo đúng quy tắc của Whisper.
      * Mỗi cửa sổ chỉ giải mã một lần: câu cuối cửa sổ không có token mốc kết thúc bị bỏ
        (_split_segments_by_timestamps "ignore the unfinished segment"; chế độ tuần tự thì seek tới mốc đó
        và giải mã lại). Với VAD, cửa sổ là các vùng có tiếng gộp tới 30 s, mỗi vùng đệm 400 ms ở hai đầu
        nên Whisper gần như luôn đóng câu. vad_filter=False thì thư viện không tự chia audio dài
        (RuntimeError "No clip timestamps found"), còn cửa sổ 30 s cố định làm rơi câu vắt qua mép cửa sổ,
        nên adapter dùng WhisperModel.transcribe tuần tự (seek đúng, ngưỡng no_speech/log_prob có hiệu lực).
      Đo trên clip_30s_en (faster-whisper-small, CPU): câu cuối của khối VAD vẫn bị rơi khi Whisper kết thúc
      bằng EOT mà không có token mốc đóng câu. Adapter chạy lại VAD (cùng VadOptions mặc định của chế độ
      theo lô, rẻ) để tìm vùng có tiếng không câu nào phủ và chép lại riêng từng vùng đó bằng
      WhisperModel.transcribe tuần tự (seek đúng, có ngưỡng no_speech) (docs/adr/0706).
      Lượt hai nới lỏng (docs/adr/1013): phần có tiếng còn sót từ 0,3 s (VAD ngưỡng 0,25) được chép lại một
      lần theo lô: mỗi phần một lát có ngữ cảnh hai bên, các lát ghép vào cửa sổ 30 s (clip_timestamps,
      without_timestamps=True: mỗi cửa sổ một câu, không rơi câu); chỉ giữ các từ nằm trong phần sót và qua
      bộ lọc ảo giác (xác suất từ, tỉ lệ nén, câu quen thuộc của Whisper, lặp câu kề). Kết quả có thêm speech
      (vùng có tiếng theo VAD ngưỡng 0,5, không đệm) để run_asr ghi uncovered_speech.
      Lượt kiểm nhảy cóc (docs/adr/1038): cùng các cửa sổ VAD, without_timestamps=True; cửa sổ mà lượt chính
      bỏ cả chuỗi từ (model nhảy qua nhiều câu nhưng mốc câu vẫn trùm lên) thì lấy lời lượt kiểm.
  CPU lai (P-core + E-core, ví dụ Intel Core Ultra 7 265KF của máy dev): kết quả int8 của CTranslate2 khác
      nhau theo loại nhân chạy phép nhân ma trận (float32 và căn mốc torch thì không), nên khi luồng rơi lúc
      vào P-core lúc vào E-core thì chạy lại cho mốc câu khác vài chục ms. Adapter ghim tiến trình vào P-core
      khi chạy int8 trên CPU lai (docs/adr/0707).
  WhisperModel(cpu_threads=0) dùng 4 luồng CTranslate2 (hoặc OMP_NUM_THREADS) khi chạy CPU.
  ctranslate2 báo hết VRAM bằng RuntimeError "CUDA failed with error out of memory" (không phải
  torch.cuda.OutOfMemoryError): adapter đổi sang AdapterError GPU_OUT_OF_MEMORY để dubcore.run trả mã 10.
  docs/dev/envs.md: import torch trước faster_whisper để ctranslate2 dùng cuBLAS/cuDNN 12.8 của wheel nvidia.
"""

from __future__ import annotations

import logging
import math
import os
import unicodedata
import zlib
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Sequence

from dubcore.audio.skips import restore_skips
from dubcore.core.interfaces import (
    AdapterBase,
    AdapterError,
    AsrResult,
    Capabilities,
    ProgressFn,
    Segment,
    Stage,
    Word,
    free_cuda,
)
from dubcore.core.registry import register

log = logging.getLogger(__name__)

LANGUAGES = frozenset({"en", "zh"})
COMPUTE_TYPES = frozenset({"default", "auto", "int8", "int8_float16", "int8_float32", "int8_bfloat16",
                           "int16", "float16", "bfloat16", "float32"})
MODEL_FILES = ("model.bin", "config.json")
# Quy tắc bỏ câu im lặng/ảo giác của Whisper (transcribe.py, chế độ tuần tự): no_speech_prob > 0,6 mà
# avg_logprob < -1,0. Chế độ theo lô không áp, adapter áp lại.
NO_SPEECH_THRESHOLD = 0.6
LOG_PROB_THRESHOLD = -1.0
LANG_DETECTION_SEGMENTS = 4      # thử tối đa 4 cửa sổ 30 s khi cửa sổ đầu chưa chắc (ngưỡng 0,5)
# Vùng có tiếng (theo VAD) không câu nào phủ, dài từ RECOVER_MIN_S giây, được chép lại tuần tự
# (docs/adr/0706). Câu đã có coi như phủ thêm RECOVER_COVER_PAD_S mỗi bên (VAD đệm 400 ms quanh lời nói);
# lát cắt đưa vào Whisper rộng thêm RECOVER_SLICE_PAD_S mỗi bên.
RECOVER_MIN_S = 0.8
RECOVER_COVER_PAD_S = 0.4
RECOVER_SLICE_PAD_S = 0.2
RECOVER_MERGE_GAP_S = 0.5
VAD_PAD_S = 0.4                  # speech_pad_ms mặc định của VadOptions (chế độ theo lô đệm vùng có tiếng)
# Lượt hai nới lỏng (docs/adr/1013), tính trên vùng có tiếng KHÔNG đệm của VAD: phần sót từ RELAXED_MIN_S
# giây (câu đã có coi như phủ thêm RELAXED_COVER_PAD_S mỗi bên); lát cắt rộng thêm tối đa RELAXED_CONTEXT_S
# mỗi bên làm ngữ cảnh (không chồng lát kề), từ được giữ khi tâm từ nằm trong phần sót nới RELAXED_WORD_TOL_S.
RELAXED_MIN_S = 0.3
RELAXED_COVER_PAD_S = 0.2
RELAXED_CONTEXT_S = 1.0
RELAXED_WORD_TOL_S = 0.1
RELAXED_MIN_WORD_PROB = 0.5      # xác suất trung bình các từ giữ lại tối thiểu
RELAXED_MAX_CLIP_S = 28.0        # lát theo lô tối đa 30 s: phần sót dài hơn được chia
RELAXED_PACK_GAP_S = 0.6         # lặng chèn giữa hai lát ghép chung một cửa sổ Whisper 30 s
VAD_THRESHOLD = 0.5              # ngưỡng Silero mặc định (chế độ theo lô, speech, uncovered_speech)
# Lượt hai tìm phần sót bằng VAD ngưỡng thấp hơn để nghe cả lời nhỏ, lời lẫn tiếng động mà ngưỡng 0,5 bỏ qua
# (chế độ theo lô không bao giờ đưa các đoạn đó vào Whisper); bộ lọc ảo giác chặn phần không phải lời.
RELAXED_VAD_THRESHOLD = 0.25
# Lấp lỗ sau căn mốc (fill_gaps, docs/adr/1021): run_asr tìm lỗ theo mốc từ đã căn và năng lượng vocals
# (dubcore.audio.gaps) rồi gọi transcribe_gaps; lời chép thêm chỉ là 1-3 từ ngay trước (hoặc ngay sau) nó
# trong ECHO_WINDOW_S giây thì là tiếng vọng của từ đó (phần ngân bị căn mốc ép ngắn) và bị bỏ; lời mà
# từ ECHO_NEAR_SHARE số chữ (tiếng Trung) hoặc số từ (thứ tiếng khác) đã có trong lời các câu sẵn có cách
# không quá ECHO_NEAR_S giây cũng bị bỏ: mốc căn lệch (lời ngân dài của kịch cổ trang dời chữ đầu/cuối câu
# 1-2 s) làm từ của câu kề rơi vào lỗ và được chép lại lần nữa.
ECHO_WINDOW_S = 0.6
ECHO_NEAR_S = 2.5
ECHO_NEAR_SHARE = 0.6
# Mảnh ngắn (tới FRAGMENT_CJK chữ Hán, hoặc một từ) chỉ giữ khi đứng riêng: không từ sẵn có nào cách nó dưới
# FRAGMENT_GAP_S giây. Mảnh dính vào câu kề là chữ đầu/cuối của câu đó bị căn mốc đẩy ra ngoài, chép lại thì
# lặp chữ, hoặc là chữ thật bị sót nhưng chia lại câu sẽ chèn nó lệch chỗ ("我给他丞准备的好酒").
FRAGMENT_CJK = 2
FRAGMENT_GAP_S = 0.3
# Bộ lọc ảo giác cho câu chép lại (cả hai lượt): tỉ lệ nén zlib như Whisper (lời lặp vòng), câu quen thuộc
# Whisper tự sinh trên đoạn lặng/nhạc (học từ phụ đề YouTube), câu lặp lời câu kề.
MAX_COMPRESSION_RATIO = 2.4
NEIGHBOR_WINDOW_S = 3.0          # câu kề: cách phần sót không quá chừng này
NEIGHBOR_MIN_CHARS = 8           # lời (đã chuẩn hoá) ngắn hơn: chỉ coi là lặp câu kề khi trùng hẳn
HALLUCINATION_PHRASES = (
    "thanksforwatching", "thankyouforwatching", "thankyousomuchforwatching", "pleasesubscribe",
    "subscribetomychannel", "likeandsubscribe", "dontforgettosubscribe", "seeyouinthenextvideo",
    "subtitlesby", "captionsby", "transcribedby", "translatedby", "amaraorg",
    "请不吝点赞", "点赞订阅", "订阅转发", "打赏支持", "明镜与点点", "字幕由", "字幕组", "中文字幕",
    "感谢观看", "谢谢观看", "谢谢大家观看", "下期再见",
    # gặp khi lấp lỗ trên đoạn nhạc của trailer (docs/adr/1021), cùng các câu cùng họ của Whisper tiếng Trung
    "字幕志愿者", "独播剧场", "yoyotelevision", "televisionseriesexclusive", "不代表本台立场", "感谢收看",
)
# CPU lai của Intel (Alder Lake trở đi) liệt kê nhân hiệu năng ở đây; máy không phải CPU lai thì không có
# file này.
PCORE_CPULIST = Path("/sys/devices/cpu_core/cpus")
# Kiểu tính không cần ghim nhân: số thực trên CPU cho cùng kết quả ở mọi loại nhân (đo, docs/adr/0707).
FLOAT_COMPUTE_TYPES = frozenset({"float32", "float16", "bfloat16", "default"})
_OOM_MARKERS = ("out of memory", "CUBLAS_STATUS_ALLOC_FAILED", "CUDNN_STATUS_ALLOC_FAILED")


def is_ct2_oom(exc: BaseException) -> bool:
    """Lỗi hết bộ nhớ GPU của ctranslate2 (RuntimeError thường, không phải lớp OOM của torch)."""
    msg = str(exc)
    return isinstance(exc, (RuntimeError, MemoryError)) and any(m in msg for m in _OOM_MARKERS)


def segment_confidence(words: list[Word], avg_logprob: float | None) -> float | None:
    """asr_confidence của câu: trung bình xác suất các từ (Whisper, theo từ); không có từ thì
    exp(avg_logprob) của khối (docs/adr/0702)."""
    probs = [w.score for w in words if w.score is not None and math.isfinite(w.score)]
    if probs:
        return max(0.0, min(1.0, sum(probs) / len(probs)))
    if avg_logprob is not None and math.isfinite(avg_logprob):
        return max(0.0, min(1.0, math.exp(avg_logprob)))
    return None


def is_hallucination(no_speech_prob: float | None, avg_logprob: float | None) -> bool:
    """Câu Whisper tự nghĩ ra trên đoạn không có lời (quy tắc no_speech của Whisper)."""
    if no_speech_prob is None or avg_logprob is None:
        return False
    return no_speech_prob > NO_SPEECH_THRESHOLD and avg_logprob < LOG_PROB_THRESHOLD


def uncovered_spans(speech: list[tuple[float, float]], covered: list[tuple[float, float]],
                    min_len: float = RECOVER_MIN_S, pad: float = RECOVER_COVER_PAD_S,
                    merge_gap: float = RECOVER_MERGE_GAP_S) -> list[tuple[float, float]]:
    """Phần của các vùng có tiếng `speech` không nằm trong câu nào của `covered` (mỗi câu nới `pad` giây mỗi
    bên); hai phần cách nhau không quá `merge_gap` giây thì nối lại; bỏ phần ngắn hơn `min_len` giây."""
    cov = sorted((max(0.0, s - pad), e + pad) for s, e in covered if e > s)
    holes: list[tuple[float, float]] = []
    for s, e in sorted(speech):
        cur = s
        for cs, ce in cov:
            if ce <= cur or cs >= e:
                continue
            if cs > cur:
                holes.append((cur, cs))
            cur = max(cur, ce)
            if cur >= e:
                break
        if cur < e:
            holes.append((cur, e))
    merged: list[tuple[float, float]] = []
    for s, e in holes:
        if merged and s - merged[-1][1] <= merge_gap:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
    return [(s, e) for s, e in merged if e - s >= min_len]


@dataclass
class WhisperAsrResult(AsrResult):
    """AsrResult kèm vùng có tiếng theo VAD Silero (giây, không đệm, theo thời gian). run_asr dùng để ghi
    uncovered_speech: phần có tiếng không câu nào phủ sau khi căn mốc (docs/adr/1013). None khi không chạy VAD
    (ngôn ngữ ngoài en/zh)."""

    speech: list[tuple[float, float]] | None = field(default=None)


def pad_spans(spans: Sequence[tuple[float, float]], pad: float,
              duration: float | None = None) -> list[tuple[float, float]]:
    """Nới mỗi vùng `pad` giây mỗi bên (kẹp trong [0, duration]) rồi gộp vùng chồng nhau: cùng phần được phủ
    như speech_pad_ms của VAD."""
    out: list[tuple[float, float]] = []
    for s, e in sorted(spans):
        a = max(0.0, s - pad)
        b = e + pad if duration is None else min(duration, e + pad)
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        elif b > a:
            out.append((a, b))
    return out


def relaxed_windows(holes: Sequence[tuple[float, float]], duration: float, context: float = RELAXED_CONTEXT_S,
                    max_clip: float = RELAXED_MAX_CLIP_S) -> list[tuple[float, float, float, float]]:
    """Lát cắt của lượt hai: (đầu lát, cuối lát, đầu phần sót, cuối phần sót). Phần sót dài quá
    max_clip - 2 × context được chia đều; ngữ cảnh mỗi bên tối đa `context` giây, không quá nửa khoảng trống
    tới phần sót kề, nên hai lát không chồng nhau và mỗi câu trả về thuộc đúng một lát."""
    parts: list[tuple[float, float]] = []
    room = max(1.0, max_clip - 2 * context)
    for lo, hi in sorted(holes):
        n = max(1, math.ceil((hi - lo) / room - 1e-9))
        step = (hi - lo) / n
        parts += [(lo + k * step, lo + (k + 1) * step) for k in range(n)]
    out: list[tuple[float, float, float, float]] = []
    for k, (lo, hi) in enumerate(parts):
        left = context if k == 0 else max(0.0, min(context, (lo - parts[k - 1][1]) / 2))
        right = context if k == len(parts) - 1 else max(0.0, min(context, (parts[k + 1][0] - hi) / 2))
        out.append((max(0.0, lo - left), min(duration, hi + right) if duration > 0 else hi + right, lo, hi))
    return out


def pack_windows(windows: Sequence[tuple[float, float, float, float]], max_len: float = RELAXED_MAX_CLIP_S,
                 gap: float = RELAXED_PACK_GAP_S) -> list[list[int]]:
    """Gom các lát (theo thứ tự) thành gói, mỗi gói là một cửa sổ Whisper: tổng độ dài các lát cộng gap giây
    lặng giữa hai lát không quá max_len. Whisper luôn mã hoá đủ 30 s cho mỗi cửa sổ nên ghép nhiều phần sót
    ngắn vào một cửa sổ (như chế độ theo lô gộp các vùng VAD) rẻ hơn nhiều so với mỗi phần sót một cửa sổ.
    Trả chỉ số lát của từng gói."""
    packs: list[list[int]] = []
    used = 0.0
    for k, (a, b, _lo, _hi) in enumerate(windows):
        length = b - a
        if packs and used + gap + length <= max_len:
            packs[-1].append(k)
            used += gap + length
        else:
            packs.append([k])
            used = length
    return packs


def compression_ratio(text: str) -> float:
    """Tỉ lệ nén zlib của lời (cách Whisper đo lời lặp vòng)."""
    data = text.encode("utf-8")
    return len(data) / len(zlib.compress(data)) if data else 0.0


def normalize_text(text: str) -> str:
    """Chữ thường, chỉ giữ chữ và số (bỏ dấu câu, khoảng trắng) để so lời."""
    return "".join(ch.lower() for ch in unicodedata.normalize("NFKC", text or "")
                   if unicodedata.category(ch)[0] in "LN")


def _distinct_tokens(text: str) -> int:
    """Số từ khác nhau (tiếng Trung: số chữ khác nhau) của lời, không tính dấu câu."""
    norm = normalize_text(text)
    if any("㐀" <= ch <= "鿿" for ch in norm):
        return len(set(norm))
    words = "".join(ch.lower() if unicodedata.category(ch)[0] in "LN" else " " for ch in text).split()
    return len(set(words))


def recovery_problem(text: str, neighbors: Sequence[str] = ()) -> str | None:
    """Lý do câu chép lại bị coi là ảo giác (None khi ổn): lời lặp vòng (tỉ lệ nén > 2,4 với từ 3 từ khác
    nhau trở lên; tiếng cười "ha ha ha..." chỉ một hai từ thì giữ để khâu dịch nhận là câu không lời), câu
    quen thuộc Whisper tự sinh trên đoạn lặng hay nhạc, hoặc lặp lời một câu kề (trùng hẳn, hoặc là chuỗi con
    từ NEIGHBOR_MIN_CHARS chữ)."""
    norm = normalize_text(text)
    if not norm:
        return "không có chữ"
    if compression_ratio(text.strip()) > MAX_COMPRESSION_RATIO and _distinct_tokens(text) >= 3:
        return "lời lặp vòng"
    if any(p in norm for p in HALLUCINATION_PHRASES):
        return "câu ảo giác quen thuộc"
    for nb in neighbors:
        other = normalize_text(nb)
        if other and (norm == other or (len(norm) >= NEIGHBOR_MIN_CHARS and norm in other)):
            return "lặp câu kề"
    return None


def hallucinated_words(words: Sequence[str]) -> set[int]:
    """Chỉ số các từ (của MỘT cửa sổ Whisper, theo thứ tự) nằm trong một câu ảo giác quen thuộc. Khi nhiều lát
    ghép chung một cửa sổ, câu ảo giác ("优优独播剧场——YoYo Television Series Exclusive") có thể trải qua
    nhiều lát; tách theo lát rồi mới lọc thì mỗi mảnh không còn khớp cụm nào, nên phải tìm trên lời cả cửa
    sổ."""
    chars: list[int] = []
    norm = ""
    for i, w in enumerate(words):
        n = normalize_text(w)
        norm += n
        chars.extend([i] * len(n))
    bad: set[int] = set()
    for phrase in HALLUCINATION_PHRASES:
        start = norm.find(phrase)
        while start >= 0:
            bad.update(chars[start:start + len(phrase)])
            start = norm.find(phrase, start + 1)
    return bad


def _tokens_of(text: str) -> list[str]:
    """Đơn vị so lời: chữ Hán từng chữ, thứ tiếng khác từng từ (chữ thường, bỏ dấu câu)."""
    norm = normalize_text(text)
    if any("\u3400" <= ch <= "\u9fff" for ch in norm):
        return [ch for ch in norm]
    return [w for w in (normalize_text(x) for x in (text or "").split()) if w]


def echo_problem(seg: Segment, segments: Sequence[Segment], window: float = ECHO_WINDOW_S,
                 near: float = ECHO_NEAR_S, share: float = ECHO_NEAR_SHARE) -> str | None:
    """Lời chép thêm là tiếng vọng của câu sẵn có (`segments`, không tính các câu cùng lượt chép thêm):
    - chỉ lặp 1-3 từ đứng ngay trước (đuôi) hoặc ngay sau (đầu) trong `window` giây: phần ngân của từ đó mà
      căn mốc ép ngắn ("我就恨" rồi "恨"), hoặc mốc từ lệch ("端妃" có "端" chép thêm ngay trước);
    - từ `share` số chữ (số từ) của nó đã có trong lời các câu cách không quá `near` giây: mốc căn lệch làm từ
      của câu kề rơi vào lỗ ("岂" 2 s trước "岂不闻");
    - mảnh ngắn (tới FRAGMENT_CJK chữ Hán, hoặc một từ) dính vào từ sẵn có (cách dưới FRAGMENT_GAP_S giây).
    """
    norm = normalize_text(seg.text)
    if not norm:
        return None
    words = sorted((w for other in segments if other is not seg for w in other.words or []
                    if (w.text or "").strip() and w.start is not None and w.end is not None),
                   key=lambda w: (float(w.start), float(w.end)))
    before = [w for w in words if -0.05 <= seg.start - float(w.end) <= window][-3:]
    after = [w for w in words if -0.05 <= float(w.start) - seg.end <= window][:3]
    tail = normalize_text("".join(w.text for w in before))
    head = normalize_text("".join(w.text for w in after))
    if tail and tail.endswith(norm):
        return "lặp từ ngay trước"
    if head and head.startswith(norm):
        return "lặp từ ngay sau"
    mine = _tokens_of(seg.text)
    if mine:
        close = {t for w in words if float(w.end) >= seg.start - near and float(w.start) <= seg.end + near
                 for t in _tokens_of(w.text)}
        if sum(t in close for t in mine) >= share * len(mine):
            return "lời đã có ở câu kề"
        cjk = any("\u3400" <= ch <= "\u9fff" for ch in "".join(mine))
        if len(mine) <= (FRAGMENT_CJK if cjk else 1) and any(
                float(w.start) < seg.end + FRAGMENT_GAP_S and float(w.end) > seg.start - FRAGMENT_GAP_S
                for w in words):
            return "mảnh dính vào câu kề"
    return None


def _neighbor_texts(segments: Sequence[Segment], lo: float, hi: float,
                    window: float = NEIGHBOR_WINDOW_S) -> list[str]:
    return [s.text for s in segments if s.end >= lo - window and s.start <= hi + window]


def parse_cpu_list(text: str) -> set[int]:
    """Danh sách CPU dạng sysfs ("0-3,8,10-11") -> tập số hiệu CPU."""
    out: set[int] = set()
    for part in text.strip().split(","):
        part = part.strip()
        if not part:
            continue
        lo, sep, hi = part.partition("-")
        first = int(lo)
        last = int(hi) if sep else first
        out.update(range(first, last + 1))
    return out


def pin_to_performance_cores(cpulist: Path = PCORE_CPULIST) -> set[int] | None:
    """Trên CPU lai, giới hạn mọi luồng của tiến trình vào các P-core đang được phép dùng (docs/adr/0707).

    Trả tập CPU sau khi ghim; None khi không phải CPU lai, không đọc được, không còn P-core nào trong tập được
    phép (cpuset của container) hoặc tiến trình vốn đã chỉ chạy trên P-core. Luồng tạo sau (CTranslate2,
    onnxruntime, OpenMP của torch) kế thừa tập CPU của luồng tạo ra nó."""
    if not hasattr(os, "sched_setaffinity") or not cpulist.is_file():
        return None
    try:
        pcores = parse_cpu_list(cpulist.read_text())
        allowed = os.sched_getaffinity(0)
    except (OSError, ValueError):
        return None
    keep = allowed & pcores
    if not keep or keep == allowed:
        return None
    try:
        tids = [int(t) for t in os.listdir("/proc/self/task")]
    except OSError:
        tids = [0]
    for tid in tids:
        try:
            os.sched_setaffinity(tid, keep)
        except OSError:      # luồng vừa kết thúc
            pass
    return keep


@register(Stage.ASR, "faster_whisper", venv="speech")
class FasterWhisperASR(AdapterBase):
    """Whisper (large-v3 ở gpu12/gpu24, small ở cpu_debug) qua faster-whisper, suy luận theo lô có VAD."""

    def __init__(self, model: str = "/data/models/faster-whisper-large-v3",
                 compute_type: str = "int8_float16", batch_size: int = 8, beam_size: int = 5,
                 vad_filter: bool = True, device: str = "cuda", word_timestamps: bool = True,
                 cpu_threads: int | None = None, recover_relaxed: bool = True,
                 fill_gaps: bool = True, check_skips: bool = True) -> None:
        problems: list[str] = []
        if not isinstance(model, str) or not model:
            problems.append(f"model phải là đường dẫn thư mục model, nhận {model!r}")
        if compute_type not in COMPUTE_TYPES:
            problems.append(f"compute_type {compute_type!r} không hợp lệ ({sorted(COMPUTE_TYPES)})")
        for name, value, hi in (("batch_size", batch_size, 64), ("beam_size", beam_size, 20)):
            if not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= hi:
                problems.append(f"{name} phải là số nguyên 1..{hi}, nhận {value!r}")
        if not all(isinstance(v, bool) for v in (vad_filter, word_timestamps, recover_relaxed, fill_gaps,
                                                 check_skips)):
            problems.append("vad_filter, word_timestamps, recover_relaxed, fill_gaps, check_skips phải là "
                            "true/false")
        if not isinstance(device, str) or not (device == "cpu" or device.startswith("cuda")):
            problems.append(f"device phải là cpu hoặc cuda[:n], nhận {device!r}")
        if cpu_threads is not None and (not isinstance(cpu_threads, int) or isinstance(cpu_threads, bool)
                                        or cpu_threads < 1):
            problems.append(f"cpu_threads phải là số nguyên >= 1 hoặc bỏ trống, nhận {cpu_threads!r}")
        if problems:
            raise AdapterError("INVALID_ADAPTER_PARAMS", "faster_whisper: " + "; ".join(problems))
        self.model = model
        self.compute_type = compute_type
        self.batch_size = batch_size
        self.beam_size = beam_size
        self.vad_filter = vad_filter
        self.device = device
        self.word_timestamps = word_timestamps
        self.cpu_threads = cpu_threads            # luồng CTranslate2 khi chạy CPU (docs/adr/0705)
        self.recover_relaxed = recover_relaxed    # lượt hai cho phần có tiếng còn sót (docs/adr/1013)
        self.fill_gaps = fill_gaps                # run_asr lấp lỗ sau căn mốc (docs/adr/1021)
        self.check_skips = check_skips            # lượt kiểm câu bị nhảy cóc (docs/adr/1038)
        gpu = device.startswith("cuda")
        small = "small" in Path(model).name
        self.capabilities = Capabilities(
            languages=LANGUAGES,
            sample_rate=None,
            # README đo large-v2 int8 batch 8 khoảng 4,5 GB, fp16 batch 8 khoảng 6,1 GB; large-v3 chưa đo.
            vram_gb=(1.5 if small else 4.5 if compute_type.startswith("int8") else 6.1) if gpu else 0.0,
            needs_gpu=gpu,
            license="faster-whisper MIT; trọng số Whisper MIT",
            notes=("Nhận ngôn ngữ tự động (chỉ en, zh; ngôn ngữ khác dừng ở LANGUAGE_NOT_SUPPORTED); "
                   "VAD Silero; câu theo mốc thời gian của Whisper; asr_confidence là trung bình xác suất "
                   "các từ."),
        )
        self._model: Any = None
        self._pipeline: Any = None

    # ---- vòng đời ----

    def load(self) -> None:
        if self._model is None:
            self.wrap_load(self._load)  # lỗi nạp -> MODEL_LOAD_FAILED; OOM -> GPU_OUT_OF_MEMORY

    def _load(self) -> None:
        path = Path(self.model)
        missing = [f for f in MODEL_FILES if not (path / f).is_file()]
        if not path.is_dir() or missing:
            # Không để faster-whisper hiểu chuỗi là tên model rồi tải từ Hugging Face.
            raise AdapterError("MODEL_LOAD_FAILED",
                               f"faster_whisper: thư mục model {path} thiếu {missing or list(MODEL_FILES)} "
                               "(tải bằng scripts/fetch_models.py)")
        device, index = _split_device(self.device)
        if device == "cuda":
            # nạp cuBLAS/cuDNN 12.8 của wheel nvidia trước ctranslate2 (docs/dev/envs.md)
            import torch

            if not torch.cuda.is_available():
                raise AdapterError("MODEL_LOAD_FAILED",
                                   f"faster_whisper: device {self.device} nhưng máy không có CUDA")
        elif self.compute_type not in FLOAT_COMPUTE_TYPES:
            pinned = pin_to_performance_cores()
            if pinned is not None:
                log.info("faster_whisper: CPU lai, ghim tiến trình vào P-core %s để int8 cho kết quả tái lập "
                         "được (docs/adr/0707)", sorted(pinned))
        from faster_whisper import BatchedInferencePipeline, WhisperModel

        try:
            model = WhisperModel(str(path), device=device, device_index=index, compute_type=self.compute_type,
                                 cpu_threads=self.cpu_threads or 0)
        except Exception as e:
            if is_ct2_oom(e):
                raise AdapterError("GPU_OUT_OF_MEMORY", f"faster_whisper: hết VRAM khi nạp model: {e}") from e
            raise
        self._model = model
        self._pipeline = BatchedInferencePipeline(model=model)

    def unload(self) -> None:
        self._pipeline = None
        model, self._model = self._model, None
        if model is not None:
            try:
                model.model.unload_model()   # ctranslate2 trả VRAM ngay, không chờ gc
            except Exception:  # bản ctranslate2 cũ không có unload_model: gc vẫn dọn
                pass
            del model
        free_cuda()

    # ---- chép lời ----

    def transcribe(self, audio: Path, language: str | None, progress: ProgressFn) -> AsrResult:
        if self._pipeline is None:
            raise AdapterError("MODEL_NOT_LOADED", "gọi load() trước")
        if language is not None and language not in LANGUAGES:
            raise AdapterError("LANGUAGE_NOT_SUPPORTED",
                               f"faster_whisper chỉ chép lời en, zh; nhận {language}",
                               detected_lang=language, detected_lang_prob=None)
        audio = Path(audio)
        if not audio.is_file():
            raise AdapterError("FFMPEG_FAILED", f"faster_whisper: không có file audio {audio}")
        try:
            return self._transcribe(audio, language, progress)
        except AdapterError:
            raise
        except Exception as e:
            if is_ct2_oom(e):
                raise AdapterError("GPU_OUT_OF_MEMORY", f"faster_whisper: hết VRAM khi chép lời: {e}") from e
            raise

    def _transcribe(self, audio: Path, language: str | None, progress: ProgressFn) -> AsrResult:
        from faster_whisper.audio import decode_audio

        sr = int(self._model.feature_extractor.sampling_rate)
        samples = decode_audio(str(audio), sampling_rate=sr)
        duration = len(samples) / sr
        progress(0.02, "Đang nhận biết ngôn ngữ" if language is None else "Đang nhận dạng lời thoại")
        if self.vad_filter:
            seg_iter, info = self._pipeline.transcribe(
                samples, language=language, beam_size=self.beam_size, batch_size=self.batch_size,
                vad_filter=True, word_timestamps=self.word_timestamps, without_timestamps=False,
                language_detection_segments=LANG_DETECTION_SEGMENTS)
        else:
            # Tắt VAD: giải mã tuần tự cả file (chế độ theo lô không chia được audio dài khi không có VAD).
            # Không đặt câu trước làm ngữ cảnh, như chế độ theo lô, để tránh lặp câu trên phim dài.
            seg_iter, info = self._model.transcribe(
                samples, language=language, beam_size=self.beam_size, vad_filter=False,
                word_timestamps=self.word_timestamps, condition_on_previous_text=False,
                language_detection_segments=LANG_DETECTION_SEGMENTS)
        detected = str(info.language or "")
        prob = float(info.language_probability) if language is None else 1.0
        if language is None:
            log.info("faster_whisper: nhận ra ngôn ngữ %s (p=%.3f), %.1f/%.1f s có tiếng sau VAD", detected,
                     prob, float(info.duration_after_vad or 0.0), duration)
        supported = language is not None or detected in LANGUAGES
        segments: list[Segment] = []
        dropped = 0
        reached = 0.0                     # giây âm thanh đã chép (không lùi khi câu sau kết thúc sớm hơn)
        done = 0.05                       # tiến độ đã báo (không lùi)
        for raw in seg_iter:
            seg = self._to_segment(raw, len(segments) + 1, duration)
            if seg is None:
                dropped += 1
                continue
            segments.append(seg)
            reached = max(reached, seg.end)
            done = 0.05 + 0.95 * min(1.0, reached / duration if duration > 0 else 1.0)
            progress(done, f"Đã nhận dạng {int(reached)}/{int(round(duration))} giây âm thanh")
            if not supported:
                # Ngôn ngữ ngoài en/zh: một câu là đủ làm bằng chứng có lời nói; run_asr báo
                # LANGUAGE_NOT_SUPPORTED, không chép hết cả phim bằng ngôn ngữ không dùng được.
                break
        close = getattr(seg_iter, "close", None)
        if callable(close):
            close()
        if supported and segments and self.vad_filter and self.check_skips and self.word_timestamps:
            progress(max(done, 0.97), "Đang kiểm tra câu thoại bị bỏ sót")
            segments = self._restore_skips(samples, segments, language or detected, duration)
        speech: list[tuple[float, float]] | None = None
        if supported and duration > 0:
            speech = self._speech_spans(samples, sr)
        if self.vad_filter and speech is not None:
            lang = language or detected
            found = self._recover(samples, sr, segments, lang, pad_spans(speech, VAD_PAD_S, duration))
            if found:
                log.info("faster_whisper: chép lại %d câu ở vùng có tiếng bị bỏ sót", len(found))
                segments = _renumber(segments + found)
            if self.recover_relaxed:
                progress(max(done, 0.99), "Đang nghe lại các đoạn có tiếng chưa nhận ra")
                cand = speech if RELAXED_VAD_THRESHOLD >= VAD_THRESHOLD else \
                    self._speech_spans(samples, sr, RELAXED_VAD_THRESHOLD)
                found = self._recover_relaxed(samples, sr, segments, lang, cand)
                if found:
                    log.info("faster_whisper: lượt hai chép lại thêm %d câu", len(found))
                    segments = _renumber(segments + found)
        if dropped:
            log.info("faster_whisper: bỏ %d câu không có lời (no_speech_prob cao, avg_logprob thấp)", dropped)
        progress(1.0, f"Đã nhận dạng {int(round(duration))}/{int(round(duration))} giây âm thanh")
        return WhisperAsrResult(segments=segments, language=language or detected, language_prob=prob,
                                speech=speech)

    def _restore_skips(self, samples: Any, segments: list[Segment], language: str,
                       duration: float) -> list[Segment]:
        """Chép lại cùng các cửa sổ VAD không có token mốc rồi bù lời mà lượt chính nhảy cóc
        (dubcore.audio.skips, docs/adr/1038)."""
        if hasattr(self._pipeline, "last_speech_timestamp"):
            self._pipeline.last_speech_timestamp = 0.0
        seg_iter, _info = self._pipeline.transcribe(
            samples, language=language, beam_size=self.beam_size, batch_size=self.batch_size, vad_filter=True,
            word_timestamps=True, without_timestamps=True)
        windows = [s for s in (self._to_segment(raw, 0, duration) for raw in seg_iter) if s is not None]
        fixed, runs = restore_skips(segments, windows, language, recovery_problem)
        for run in runs:
            log.warning("faster_whisper: lượt chính nhảy cóc %.2f-%.2f (%d từ), chép lại: %s", run[0].start,
                        run[-1].end, len(run), " ".join(w.text for w in run)[:300])
        return _renumber(fixed) if runs else segments

    def _speech_spans(self, samples: Any, sr: int,
                      threshold: float = VAD_THRESHOLD) -> list[tuple[float, float]]:
        """Vùng có tiếng theo VAD Silero, không đệm: cùng VadOptions mặc định của
        BatchedInferencePipeline.transcribe (ngưỡng 0,5, chunk_length 30 s, min_silence_duration_ms 160) nhưng
        speech_pad_ms 0; pad_spans(..., VAD_PAD_S) cho lại đúng phần mà chế độ theo lô đưa vào Whisper."""
        from faster_whisper.vad import VadOptions, get_speech_timestamps

        chunk = float(getattr(self._model.feature_extractor, "chunk_length", 30) or 30)
        spans = get_speech_timestamps(samples, VadOptions(threshold=threshold, max_speech_duration_s=chunk,
                                                          min_silence_duration_ms=160, speech_pad_ms=0),
                                      sampling_rate=sr)
        return [(float(t["start"]) / sr, float(t["end"]) / sr) for t in spans if t["end"] > t["start"]]

    def _recover(self, samples: Any, sr: int, segments: list[Segment], language: str,
                 speech: list[tuple[float, float]]) -> list[Segment]:
        """Chép lại tuần tự các vùng có tiếng (đã đệm như VAD của chế độ theo lô) mà chế độ theo lô bỏ sót
        (docs/adr/0706); câu chép lại qua recovery_problem không xét câu kề (docs/adr/1013)."""
        duration = len(samples) / sr
        found: list[Segment] = []
        for lo, hi in uncovered_spans(speech, [(s.start, s.end) for s in segments]):
            a = max(0.0, lo - RECOVER_SLICE_PAD_S)
            b = min(duration, hi + RECOVER_SLICE_PAD_S)
            piece = samples[int(a * sr):int(b * sr)]
            seg_iter, _info = self._model.transcribe(
                piece, language=language, beam_size=self.beam_size, vad_filter=False,
                word_timestamps=self.word_timestamps, condition_on_previous_text=False,
                temperature=0.0)   # như chế độ theo lô: không lấy mẫu ngẫu nhiên, chạy lại ra cùng kết quả
            for raw in seg_iter:
                seg = self._to_segment(raw, 0, b - a)
                if seg is None:
                    continue
                seg = _shift(seg, a)
                if seg.words:
                    # Giải mã tuần tự trên lát cắt hay mở câu bằng mốc <|0.00|> (đầu lát, trước lời nói):
                    # thu mốc câu về từ đầu và từ cuối theo mốc từ của Whisper.
                    ws = min(w.start for w in seg.words)
                    we = max(w.end for w in seg.words)
                    if we > ws:
                        seg = replace(seg, start=max(seg.start, ws), end=min(seg.end, we))
                mid = (seg.start + seg.end) / 2
                if not lo - RECOVER_SLICE_PAD_S <= mid <= hi + RECOVER_SLICE_PAD_S:   # không chép trùng câu
                    continue
                # Lát của lượt một không có lời câu kề (câu đã có coi như phủ thêm 0,4 s, lát chỉ rộng 0,2 s)
                # nên không xét lặp câu kề: tiếng gọi lặp lại ("Mirabel!") là lời thật.
                problem = recovery_problem(seg.text)
                if problem:
                    log.info("faster_whisper: bỏ câu chép lại %.2f-%.2f %r (%s)", seg.start, seg.end,
                             seg.text, problem)
                    continue
                found.append(seg)
        return found

    def _recover_relaxed(self, samples: Any, sr: int, segments: list[Segment], language: str,
                         speech: list[tuple[float, float]]) -> list[Segment]:
        """Lượt hai (docs/adr/1013): phần có tiếng (speech: VAD ngưỡng RELAXED_VAD_THRESHOLD, không đệm) còn
        sót từ RELAXED_MIN_S giây sau lượt một được chép lại một lần theo lô (_relaxed_words), mỗi phần một
        lát có ngữ cảnh hai bên. Chỉ giữ các từ có tâm nằm trong phần sót; câu bị bỏ khi xác suất trung bình
        các từ giữ lại dưới RELAXED_MIN_WORD_PROB hoặc recovery_problem (có xét lặp câu kề). Cùng ngôn ngữ,
        nhiệt độ 0 như lượt một nên chạy lại ra cùng kết quả."""
        duration = len(samples) / sr
        holes = uncovered_spans(speech, [(s.start, s.end) for s in segments], min_len=RELAXED_MIN_S,
                                pad=RELAXED_COVER_PAD_S, merge_gap=RECOVER_MERGE_GAP_S)
        if not holes:
            return []
        windows = relaxed_windows(holes, duration)
        log.info("faster_whisper: lượt hai nghe lại %d đoạn có tiếng chưa nhận ra (%.1f giây)", len(windows),
                 sum(hi - lo for _a, _b, lo, hi in windows))
        found, rejected = self._decode_windows(samples, sr, windows, language, segments, echo=False)
        if rejected:
            log.info("faster_whisper: lượt hai bỏ %d câu nghi ảo giác", rejected)
        return found

    def transcribe_gaps(self, audio: Path, gaps: Sequence[tuple[float, float]], language: str,
                        segments: Sequence[Segment], progress: ProgressFn | None = None) -> list[Segment]:
        """Chép lại các lỗ run_asr tìm thấy sau căn mốc (docs/adr/1021; gọi sau load()). Như lượt hai: mỗi
        lỗ một lát có ngữ cảnh tối đa 1 s mỗi bên, các lát ghép vào cửa sổ 28 s, chép MỘT lần theo lô (nhiệt
        độ 0, cùng ngôn ngữ); giữ từ có tâm trong lỗ; bỏ câu xác suất từ trung bình dưới 0,5, câu ảo giác quen
        thuộc, lời lặp vòng, lặp câu kề, và tiếng vọng của từ ngay trước/sau (echo_problem). Trả câu mới
        (id 0) theo thời gian, mốc cả file."""
        if self._pipeline is None:
            raise AdapterError("MODEL_NOT_LOADED", "gọi load() trước")
        if not gaps:
            return []
        from faster_whisper.audio import decode_audio

        sr = int(self._model.feature_extractor.sampling_rate)
        try:
            samples = decode_audio(str(audio), sampling_rate=sr)
            windows = relaxed_windows(sorted(gaps), len(samples) / sr)
            log.info("faster_whisper: lấp lỗ, nghe lại %d đoạn có tiếng chưa có từ nào (%.1f giây)",
                     len(windows), sum(hi - lo for _a, _b, lo, hi in windows))
            if progress is not None:
                progress(0.0, "Đang nghe lại các đoạn có tiếng chưa có lời")
            found, rejected = self._decode_windows(samples, sr, windows, language, list(segments), echo=True)
        except AdapterError:
            raise
        except Exception as e:
            if is_ct2_oom(e):
                raise AdapterError("GPU_OUT_OF_MEMORY", f"faster_whisper: hết VRAM khi lấp lỗ: {e}") from e
            raise
        log.info("faster_whisper: lấp lỗ thêm %d câu, bỏ %d câu nghi ảo giác", len(found), rejected)
        if progress is not None:
            progress(1.0, f"Đã nghe lại {len(windows)} đoạn")
        return sorted(found, key=lambda s: (s.start, s.end))

    def _decode_windows(self, samples: Any, sr: int, windows: Sequence[tuple[float, float, float, float]],
                        language: str, segments: list[Segment], echo: bool) -> tuple[list[Segment], int]:
        """Chép các lát (_relaxed_words) rồi lọc câu (lượt hai và lấp lỗ): trả (câu giữ lại, số câu bị bỏ)."""
        duration = len(samples) / sr
        words = self._relaxed_words(samples, sr, windows, language)
        found: list[Segment] = []
        rejected = 0
        for k, (_a, _b, lo, hi) in enumerate(windows):
            seg = self._relaxed_segment(words.get(k, []), lo, hi, duration)
            if seg is None:
                continue
            problem = None
            if seg.asr_confidence is None or seg.asr_confidence < RELAXED_MIN_WORD_PROB:
                problem = f"độ tin cậy {seg.asr_confidence}"
            else:
                problem = recovery_problem(seg.text, _neighbor_texts(segments + found, lo, hi))
                if problem is None and echo:
                    problem = echo_problem(seg, segments)
            if problem:
                rejected += 1
                log.info("faster_whisper: bỏ câu chép lại %.2f-%.2f %r (%s)", seg.start, seg.end, seg.text,
                         problem)
                continue
            found.append(seg)
        return found, rejected

    def _relaxed_words(self, samples: Any, sr: int, windows: Sequence[tuple[float, float, float, float]],
                       language: str) -> dict[int, list[tuple[str, float, float, float | None]]]:
        """Chép các lát của lượt hai trong một lệnh theo lô: lát được ghép thành gói (pack_windows, lặng
        RELAXED_PACK_GAP_S giữa hai lát), mỗi gói một cửa sổ (clip_timestamps, without_timestamps=True nên
        không rơi câu nào). Mốc từ đổi từ mốc trong gói về mốc của cả file; từ nằm trong khoảng lặng chèn thêm
        bị bỏ. Trả {chỉ số lát: [(từ, đầu, cuối, xác suất)]}."""
        import numpy as np

        packs = pack_windows(windows)
        gap = np.zeros(int(round(RELAXED_PACK_GAP_S * sr)), dtype=samples.dtype)
        parts: list[Any] = []
        clips: list[dict[str, float]] = []
        places: list[list[tuple[int, float, float]]] = []    # mỗi gói: (lát, đầu trong mảng ghép, độ dài)
        pos = 0
        for pack in packs:
            first = pos
            place: list[tuple[int, float, float]] = []
            for j, k in enumerate(pack):
                a, b, _lo, _hi = windows[k]
                piece = samples[int(a * sr):int(b * sr)]
                if j:
                    parts.append(gap)
                    pos += len(gap)
                place.append((k, pos / sr, len(piece) / sr))
                parts.append(piece)
                pos += len(piece)
            clips.append({"start": first / sr, "end": pos / sr})
            places.append(place)
        if hasattr(self._pipeline, "last_speech_timestamp"):
            self._pipeline.last_speech_timestamp = 0.0    # mốc từ của gói không phụ thuộc lượt trước
        seg_iter, _info = self._pipeline.transcribe(
            np.concatenate(parts), language=language, beam_size=self.beam_size, batch_size=self.batch_size,
            vad_filter=False, clip_timestamps=clips, word_timestamps=True, without_timestamps=True)
        # Mốc từ của chế độ theo lô là mốc trên cả mảng ghép (clip_timestamps cộng đầu gói), và các lát không
        # chồng nhau trên mảng đó, nên tâm từ chỉ thuộc tối đa một lát.
        flat = [place for pack in places for place in pack]
        out: dict[int, list[tuple[str, float, float, float | None]]] = {}
        dropped = 0
        for raw in seg_iter:
            words = [w for w in raw.words or [] if str(w.word or "").strip()]
            bad = hallucinated_words([str(w.word) for w in words])
            dropped += len(bad)
            for i, w in enumerate(words):
                if i in bad:
                    continue
                text = str(w.word)
                ws, we = float(w.start), float(w.end)
                mid = (ws + we) / 2
                for k, at, length in flat:
                    if at <= mid <= at + length:
                        a = windows[k][0]
                        out.setdefault(k, []).append((text, a + max(0.0, ws - at), a + min(length, we - at),
                                                      _num(w.probability)))
                        break
        close = getattr(seg_iter, "close", None)
        if callable(close):
            close()
        if dropped:
            log.info("faster_whisper: bỏ %d từ thuộc câu ảo giác quen thuộc trải qua nhiều lát", dropped)
        return out

    def _relaxed_segment(self, words: Sequence[tuple[str, float, float, float | None]], lo: float, hi: float,
                         duration: float) -> Segment | None:
        """Câu của lượt hai từ các từ (mốc cả file) có tâm nằm trong [lo, hi] (nới RELAXED_WORD_TOL_S): lời là
        các từ nối lại (từ của faster-whisper đã kèm dấu cách đứng trước và dấu câu); None khi không còn từ
        nào có chữ."""
        kept = [w for w in words if lo - RELAXED_WORD_TOL_S <= (w[1] + w[2]) / 2 <= hi + RELAXED_WORD_TOL_S]
        text = "".join(w[0] for w in kept).strip()
        if not kept or not any(ch.isalnum() for ch in text):
            return None
        start = max(0.0, min(w[1] for w in kept))
        end = max(w[2] for w in kept)
        end = min(end, duration) if duration > 0 else end
        if end <= start:
            return None
        out = [Word(text=t.strip(), start=min(max(ws, start), end), end=min(max(we, start), end), score=prob)
               for t, ws, we, prob in kept if t.strip()]
        return Segment(id=0, start=start, end=end, text=text, words=out if self.word_timestamps else [],
                       asr_confidence=segment_confidence(out, None))

    def _to_segment(self, raw: Any, idx: int, duration: float) -> Segment | None:
        text = str(raw.text or "").strip()
        if not text or is_hallucination(_num(raw.no_speech_prob), _num(raw.avg_logprob)):
            return None
        if not any(ch.isalnum() for ch in text):   # chỉ ký hiệu (♪, ...) hoặc dấu câu
            return None
        start = max(0.0, float(raw.start))
        end = min(float(raw.end), duration) if duration > 0 else float(raw.end)
        if end <= start:
            return None
        words: list[Word] = []
        for w in raw.words or []:
            wt = str(w.word or "").strip()
            if not wt:
                continue
            ws = min(max(float(w.start), start), end)
            we = min(max(float(w.end), ws), end)
            words.append(Word(text=wt, start=ws, end=we, score=_num(w.probability)))
        return Segment(id=idx, start=start, end=end, text=text, words=words,
                       asr_confidence=segment_confidence(words, _num(raw.avg_logprob)))


def _renumber(segments: list[Segment]) -> list[Segment]:
    """Sắp câu theo thời gian, đánh số lại từ 1."""
    merged = sorted(segments, key=lambda s: (s.start, s.end))
    return [replace(s, id=i) for i, s in enumerate(merged, start=1)]


def _shift(seg: Segment, offset: float) -> Segment:
    """Dời mốc câu và từ (chép trên lát cắt bắt đầu ở `offset` giây) về mốc của cả file."""
    words = [replace(w, start=w.start + offset, end=w.end + offset) for w in seg.words or []]
    return replace(seg, start=seg.start + offset, end=seg.end + offset, words=words)


def _num(x: Any) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _split_device(device: str) -> tuple[str, int]:
    """"cuda:1" -> ("cuda", 1); "cpu" -> ("cpu", 0)."""
    if ":" in device:
        name, _, idx = device.partition(":")
        try:
            return name, int(idx)
        except ValueError:
            raise AdapterError("INVALID_ADAPTER_PARAMS",
                               f"faster_whisper: device {device!r} sai dạng") from None
    return device, 0


__all__ = ["FasterWhisperASR", "WhisperAsrResult", "compression_ratio", "echo_problem", "hallucinated_words",
           "is_ct2_oom", "is_hallucination", "normalize_text", "pad_spans", "parse_cpu_list",
           "pin_to_performance_cores", "recovery_problem", "relaxed_windows", "segment_confidence",
           "uncovered_spans"]
