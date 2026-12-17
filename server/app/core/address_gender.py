"""Đổi từ gọi và từ tự xưng khi người dùng sửa giới tính của một nhân vật (docs/adr/1036).

Chỉ đổi bằng luật, không gọi LLM: từ mang giới tính ngược với giới tính mới được thay bằng từ tương ứng
(anh ↔ chị, ông ↔ bà, chú ↔ cô…); từ trung tính (tôi, em, cháu, bác, bạn, mày…) giữ nguyên. "cô" khi đổi sang
nam phụ thuộc tuổi: người lớn tuổi là "chú", còn lại là "cậu", khớp cách address_suggest gợi ý (dubcore
translate/address.py). Viết hoa chữ đầu được giữ.
"""

from __future__ import annotations

from typing import Any, Literal

Gender = Literal["male", "female"]

# Cờ trong speakers.relation: giới tính do người dùng đặt; nhập lại address_suggest hay story không ghi đè.
USER_GENDER_KEY = "gender_by_user"

# Nam -> nữ. Cụm nhiều chữ đứng trước để khớp trọn cụm.
_TO_FEMALE: dict[str, str] = {
    "anh ấy": "chị ấy",
    "anh trai": "chị gái",
    "anh hai": "chị hai",
    "ông anh": "bà chị",
    "ông chủ": "bà chủ",
    "ông xã": "bà xã",
    "cụ ông": "cụ bà",
    "bác trai": "bác gái",
    "cậu ấy": "cô ấy",
    "em trai": "em gái",
    "con trai": "con gái",
    "cháu trai": "cháu gái",
    "đại ca": "đại tỷ",
    "anh": "chị",
    "ông": "bà",
    "chú": "cô",
    "cậu": "cô",
    "thầy": "cô",
    "bố": "mẹ",
    "cha": "mẹ",
    "ba": "má",
    "chàng": "nàng",
    "chồng": "vợ",
    "lão": "bà",
    "huynh": "tỷ",
}

# Nữ -> nam; "cô" xử lý riêng theo tuổi.
_TO_MALE: dict[str, str] = {
    "chị ấy": "anh ấy",
    "cô ấy": "anh ấy",
    "chị gái": "anh trai",
    "chị hai": "anh hai",
    "bà chị": "ông anh",
    "bà chủ": "ông chủ",
    "bà xã": "ông xã",
    "cụ bà": "cụ ông",
    "bác gái": "bác trai",
    "em gái": "em trai",
    "con gái": "con trai",
    "cháu gái": "cháu trai",
    "đại tỷ": "đại ca",
    "chị": "anh",
    "bà": "ông",
    "dì": "chú",
    "mẹ": "bố",
    "má": "ba",
    "nàng": "chàng",
    "vợ": "chồng",
    "tỷ": "huynh",
}


def _keep_case(original: str, replaced: str) -> str:
    return replaced[:1].upper() + replaced[1:] if original[:1].isupper() else replaced


def swap_gender_term(term: str | None, gender: Gender | None, *, older: bool = False) -> str | None:
    """Từ gọi hoặc tự xưng hợp với giới tính mới; gender None (chưa rõ) hoặc từ trung tính thì giữ nguyên.

    older: người được gọi (hoặc người tự xưng) lớn tuổi; chỉ dùng khi đổi "cô" sang nam ("chú" thay vì "cậu").
    """
    if not term or gender is None:
        return term
    key = " ".join(term.strip().lower().split())
    if gender == "female":
        new = _TO_FEMALE.get(key)
    elif key == "cô":
        new = "chú" if older else "cậu"
    else:
        new = _TO_MALE.get(key)
    return _keep_case(term.strip(), new) if new else term


def keep_user_gender(old: dict[str, Any] | None, new: dict[str, Any] | None) -> dict[str, Any] | None:
    """relation mới từ máy (address_suggest) nhưng giữ giới tính người dùng đã đặt trong relation cũ."""
    if not old or not old.get(USER_GENDER_KEY):
        return new
    return {**(new or {}), "gender": old.get("gender"), USER_GENDER_KEY: True}
