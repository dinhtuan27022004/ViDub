"""ID: tiền tố + 8 ký tự base32 Crockford viết thường, ID suy ra (seg_, spk_, response_code, GD-/HĐ-)."""

from __future__ import annotations

import re

import pytest

from app import ids
from app.ids import IdPrefix

SPEC_EXAMPLES = {
    IdPrefix.JOB: "job_7k2m9qxa",
    IdPrefix.VOICE: "voice_3h8d1x7k",
    IdPrefix.TASK: "task_k2p9x4mz",
    IdPrefix.MOS_SET: "set_4m8q2x7c",
    IdPrefix.MOS_ITEM: "mi_q7w2k9ze",
    IdPrefix.MOS_SESSION: "mos_5q8w2e3r",
    IdPrefix.USER: "usr_4k8m2q7x",
    IdPrefix.LEDGER: "led_8r2t4v6x",
    IdPrefix.HOLD: "hld_6t2k9w4p",
    IdPrefix.ORDER: "ord_3x7m2k9q",
    IdPrefix.PACK: "pack_3p5r7t9v",
}


def test_alphabet_is_crockford_lowercase() -> None:
    assert ids.CROCKFORD_ALPHABET == "0123456789abcdefghjkmnpqrstvwxyz"
    assert len(ids.CROCKFORD_ALPHABET) == 32
    for excluded in "ilou":
        assert excluded not in ids.CROCKFORD_ALPHABET


def test_every_spec_prefix_is_listed() -> None:
    assert {prefix.value for prefix in IdPrefix} == {
        "job",
        "voice",
        "task",
        "set",
        "mi",
        "mos",
        "usr",
        "led",
        "hld",
        "ord",
        "pack",
        "aud",
        "pev",  # payment_events, docs/adr/1029
    }


@pytest.mark.parametrize("prefix", list(IdPrefix))
def test_new_id_format(prefix: IdPrefix) -> None:
    for _ in range(200):
        value = ids.new_id(prefix)
        assert re.fullmatch(rf"{prefix.value}_[0-9a-hjkmnp-tv-z]{{8}}", value), value
        assert ids.is_valid_id(value, prefix)


@pytest.mark.parametrize(("prefix", "example"), list(SPEC_EXAMPLES.items()))
def test_spec_examples_are_valid(prefix: IdPrefix, example: str) -> None:
    assert ids.is_valid_id(example, prefix)


def test_system_user_is_valid_user_id() -> None:
    assert ids.SYSTEM_USER_ID == "usr_00000001"
    assert ids.is_valid_id(ids.SYSTEM_USER_ID, IdPrefix.USER)


@pytest.mark.parametrize(
    "value",
    [
        "job_7K2M9QXA",  # chữ hoa
        "job_7k2m9qx",  # 7 ký tự
        "job_7k2m9qxab",  # 9 ký tự
        "job_7k2m9qxi",  # i không thuộc bảng chữ
        "job_7k2m9qxu",
        "voice_7k2m9qxa",  # sai tiền tố
        "job-7k2m9qxa",
        "../../etc/pas",
        "",
        None,
        12,
    ],
)
def test_invalid_job_ids(value: object) -> None:
    assert not ids.is_valid_id(value, IdPrefix.JOB)
    with pytest.raises(ValueError, match="ID không hợp lệ"):
        ids.ensure_id(value, IdPrefix.JOB)


def test_encode_crockford_is_40_bits() -> None:
    assert ids.encode_crockford(0) == "00000000"
    assert ids.encode_crockford(1) == "00000001"
    assert ids.encode_crockford(2**40 - 1) == "zzzzzzzz"
    with pytest.raises(ValueError, match="quá lớn"):
        ids.encode_crockford(2**40)
    with pytest.raises(ValueError, match="không âm"):
        ids.encode_crockford(-1)


def test_new_unique_id_retries_on_collision() -> None:
    seen: list[str] = []

    def exists(candidate: str) -> bool:
        seen.append(candidate)
        return len(seen) < 3  # hai lần đầu "trùng"

    value = ids.new_unique_id(IdPrefix.JOB, exists)
    assert len(seen) == 3
    assert value == seen[-1]


def test_new_unique_id_gives_up() -> None:
    with pytest.raises(RuntimeError, match="Không sinh được ID"):
        ids.new_unique_id(IdPrefix.TASK, lambda _candidate: True, attempts=3)


def test_segment_ids() -> None:
    assert ids.segment_id(12) == "seg_00012"
    assert ids.segment_id(1) == "seg_00001"
    assert ids.segment_id(123456) == "seg_123456"
    assert ids.parse_segment_id("seg_00012") == 12
    assert ids.parse_segment_id("seg_123456") == 123456
    for bad in ["seg_12", "seg_00000", "seg_0001a", "SEG_00012", "seg_000012", "spk_0"]:
        assert ids.parse_segment_id(bad) is None, bad
    with pytest.raises(ValueError, match="đánh từ 1"):
        ids.segment_id(0)


def test_speaker_ids() -> None:
    assert ids.speaker_id("SPK_0") == "spk_0"
    assert ids.speaker_label_for_index(2) == "SPK_2"
    assert ids.parse_speaker_id("spk_12") == "SPK_12"
    for bad in ["SPK_0", "spk_", "spk_01", "spk_a", "spk_-1"]:
        assert ids.parse_speaker_id(bad) is None, bad
    with pytest.raises(ValueError, match="label nhân vật"):
        ids.speaker_id("SPK_../x")


def test_response_code_round_trip() -> None:
    assert ids.response_code("mos_5q8w2e3r") == "5Q8W-2E3R"
    assert ids.session_id_from_response_code("5Q8W-2E3R") == "mos_5q8w2e3r"
    assert ids.session_id_from_response_code("5q8w2e3r") == "mos_5q8w2e3r"
    assert ids.session_id_from_response_code(" 5q8w-2E3R ") == "mos_5q8w2e3r"
    # Crockford: O đọc là 0, I và L đọc là 1.
    assert ids.session_id_from_response_code("5Q8W-2E3O") == "mos_5q8w2e30"
    assert ids.session_id_from_response_code("IL00-0000") == "mos_11000000"
    for bad in ["5Q8W-2E3", "5Q8W--2E3R", "5Q8W_2E3R", "5Q8W-2E3U", ""]:
        assert ids.session_id_from_response_code(bad) is None, bad


def test_order_codes() -> None:
    assert ids.order_code(10567) == "GD-10567"
    assert ids.invoice_no(10567) == "HĐ-10567"
    assert ids.order_number("GD-10567") == 10567
    assert ids.invoice_no_for_order_code("GD-10507") == "HĐ-10507"
    assert ids.simulated_provider_ref("ord_3x7m2k9q") == "SIM-3X7M2K9Q"
    with pytest.raises(ValueError, match="mã đơn"):
        ids.order_number("HĐ-1")
