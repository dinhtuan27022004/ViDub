"""tts.hash (dubcore.tts.hashing): đổi khi văn bản, chế độ giọng, file mẫu, khe, mức, adapter, checkpoint hay
seed đổi; checkpoint_id chỉ lấy tham số trỏ tới model."""

from __future__ import annotations

from typing import Any

import pytest

from dubcore.tts.hashing import HASH_LEN, checkpoint_id, tts_hash

BASE: dict[str, Any] = dict(
    vi="Sao giờ anh mới tới?",
    voice_mode="clone",
    ref_path="refs/SPK_0.wav",
    ref_digest="a" * 16,
    target_duration=2.68,
    duration_mode=2,
    adapter="indextts2_vi",
    checkpoint='{"model_dir": "/data/models/index-tts-2-vietnamese"}',
    seed=1234,
)


def test_stable_and_hex() -> None:
    h = tts_hash(**BASE)
    assert h == tts_hash(**dict(BASE)) and len(h) == HASH_LEN and int(h, 16) >= 0
    assert tts_hash(**{**BASE, "target_duration": 2.6800001}) == h  # khe làm tròn 10 ms


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("vi", "Sao giờ anh mới đến?"),
        ("voice_mode", "clone_per_line"),
        ("ref_path", "refs/lines/12.wav"),
        ("ref_digest", "b" * 16),
        ("target_duration", 2.7),
        ("duration_mode", 1),
        ("adapter", "f5tts_vi"),
        ("checkpoint", '{"model_dir": "/data/models/indextts25_vi/ckpt_s2000"}'),
        ("seed", 42),
        ("voice_mode", None),
    ],
)
def test_changes_with_every_component(key: str, value: Any) -> None:
    assert tts_hash(**{**BASE, key: value}) != tts_hash(**BASE)


def test_checkpoint_id() -> None:
    st = {
        "adapter": "f5tts_vi",
        "params": {
            "ckpt_file": "/m/model.pt",
            "vocab_file": "/m/vocab.txt",
            "nfe_step": 32,
            "cfg_strength": 2.0,
            "model_dir": None,
        },
    }
    cid = checkpoint_id(st)
    assert '"ckpt_file": "/m/model.pt"' in cid and "nfe_step" not in cid and "model_dir" not in cid
    assert checkpoint_id({**st, "params": {**st["params"], "nfe_step": 16}}) == cid  # oom_fallback không đổi
    assert checkpoint_id({"adapter": "mock", "params": {}}) == "{}"
