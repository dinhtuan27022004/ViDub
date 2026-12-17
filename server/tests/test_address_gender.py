"""Luật đổi từ gọi, tự xưng theo giới tính (docs/adr/1036)."""

from __future__ import annotations

import pytest

from app.core.address_gender import swap_gender_term


@pytest.mark.parametrize(
    ("term", "gender", "older", "expected"),
    [
        ("anh", "female", False, "chị"),
        ("ông", "female", False, "bà"),
        ("chú", "female", False, "cô"),
        ("Anh", "female", False, "Chị"),
        ("anh ấy", "female", False, "chị ấy"),
        ("chị", "male", False, "anh"),
        ("bà", "male", False, "ông"),
        ("cô", "male", False, "cậu"),
        ("cô", "male", True, "chú"),
        ("mẹ", "male", False, "bố"),
        # trung tính hoặc đã đúng giới tính: giữ nguyên
        ("em", "female", False, "em"),
        ("bác", "male", False, "bác"),
        ("tôi", "female", False, "tôi"),
        ("chị", "female", False, "chị"),
        ("anh", "male", False, "anh"),
        # chưa rõ giới tính: không đổi
        ("anh", None, False, "anh"),
    ],
)
def test_swap_gender_term(term: str, gender: str | None, older: bool, expected: str) -> None:
    assert swap_gender_term(term, gender, older=older) == expected  # type: ignore[arg-type]


def test_swap_gender_term_empty() -> None:
    assert swap_gender_term(None, "male") is None
    assert swap_gender_term("", "female") == ""


def test_keep_user_gender() -> None:
    from app.core.address_gender import keep_user_gender

    machine = {"age_group": "older", "gender": "male", "role": None}
    assert keep_user_gender(None, machine) == machine
    assert keep_user_gender({"gender": "female"}, machine) == machine  # máy đoán, chưa ai sửa
    user = {"gender": "female", "gender_by_user": True}
    assert keep_user_gender(user, machine) == {
        "age_group": "older",
        "gender": "female",
        "role": None,
        "gender_by_user": True,
    }
    assert keep_user_gender(user, None) == {"gender": "female", "gender_by_user": True}
