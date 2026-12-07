"""tts.hash: khi nào một câu phải sinh giọng lại (mục Giao diện nội bộ, dubcore.tts.run).

Hash = hash(vi, voice_mode, đường dẫn và nội dung file giọng tham chiếu (với clone_per_line là file của
từng câu), target_duration, duration_mode, adapter, checkpoint, seed, mẫu cảm xúc nếu có). Đổi
options.tts.adapter thì hash của mọi câu đổi nên mọi câu được sinh lại kể cả khi only_stale=true. Nội dung
file mẫu băm bằng sha1 thay cho mtime để hash không đổi khi thư mục job được chép hay nén zip (chế độ bundle
Colab), docs/adr/0175.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Mapping

HASH_LEN = 16
# Tham số trỏ tới checkpoint/cấu hình model của adapter TTS (configs/pipeline.yaml): đổi một trong số này là
# đổi "checkpoint" nên mọi câu được sinh lại. Tham số suy luận khác (nfe_step...) không tính.
CHECKPOINT_KEYS: tuple[str, ...] = (
    "ckpt_file", "ckpt_path", "checkpoint", "checkpoint_dir", "model_dir", "model", "model_path", "cfg_path",
    "vocab_file", "duration_embedding",
)


def checkpoint_id(stage_cfg: Mapping[str, Any]) -> str:
    """Định danh checkpoint của khối stages.tts đã gộp: các tham số trỏ tới model, dạng JSON có thứ tự."""
    params = stage_cfg.get("params") or {}
    picked = {k: params[k] for k in CHECKPOINT_KEYS if k in params and params[k] not in (None, "")}
    return json.dumps(picked, sort_keys=True, ensure_ascii=False, default=str)


def tts_hash(*, vi: str, voice_mode: str | None, ref_path: str, ref_digest: str, target_duration: float,
             duration_mode: int, adapter: str, checkpoint: str, seed: int | None,
             emotion: Mapping[str, Any] | None = None) -> str:
    """16 ký tự hex đầu của sha256 trên JSON có thứ tự của các thành phần. emotion (băm mẫu cảm xúc và alpha,
    docs/adr/1020) chỉ vào hash khi câu có mẫu cảm xúc, nên câu không có mẫu giữ nguyên hash cũ."""
    payload = {
        "vi": vi,
        "voice_mode": voice_mode,
        "ref": ref_path,
        "ref_digest": ref_digest,
        "target_duration": round(float(target_duration), 2),
        "duration_mode": int(duration_mode),
        "adapter": adapter,
        "checkpoint": checkpoint,
        "seed": seed,
    }
    if emotion is not None:
        payload["emotion"] = dict(emotion)
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:HASH_LEN]


__all__ = ["CHECKPOINT_KEYS", "HASH_LEN", "checkpoint_id", "tts_hash"]
