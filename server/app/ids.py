"""ID của hệ thống: tiền tố + 8 ký tự base32 Crockford viết thường (40 bit ngẫu nhiên).

Bảng chữ Crockford gồm chữ số 0–9 và chữ a–z bỏ i, l, o, u. Không dùng ULID hay UUID. Tạo ID mới luôn
kiểm trùng (`new_unique_id`, hoặc `app.db.session.unique_id` khi kiểm bằng CSDL).

Ngoài ra có các ID suy ra (không ngẫu nhiên):
- segment: "seg_" + idx đủ 5 chữ số (seg_00012 ứng với idx 12), duy nhất trong một job;
- speaker: label SPK_n trong CSDL, id API là label viết thường (spk_0);
- response_code của phiên MOS: 8 ký tự sau "mos_" viết hoa tách đôi (mos_5q8w2e3r -> 5Q8W-2E3R);
- tài khoản hệ thống cố định usr_00000001;
- mã đơn GD-10567 và số hoá đơn HĐ-10567 lấy cùng số từ sequence;
- provider_ref của thanh toán thử: SIM- + 8 ký tự của id đơn viết hoa (SIM-3X7M2K9Q).
"""

from __future__ import annotations

import re
import secrets
from collections.abc import Callable
from enum import StrEnum

CROCKFORD_ALPHABET = "0123456789abcdefghjkmnpqrstvwxyz"
ID_RANDOM_BITS = 40
ID_SUFFIX_LENGTH = 8
_SUFFIX_PATTERN = "[0-9a-hjkmnp-tv-z]{8}"


class IdPrefix(StrEnum):
    """Mọi tiền tố ID mà kế hoạch dùng."""

    JOB = "job"
    VOICE = "voice"
    TASK = "task"
    MOS_SET = "set"
    MOS_ITEM = "mi"
    MOS_SESSION = "mos"
    USER = "usr"
    LEDGER = "led"
    HOLD = "hld"
    ORDER = "ord"
    PACK = "pack"
    AUDIT = "aud"
    PAYMENT_EVENT = "pev"


# Tài khoản hệ thống dùng cho X-API-Key, job import và script (tạo trong migration GĐ1).
SYSTEM_USER_ID = "usr_00000001"
SYSTEM_USER_EMAIL = "service@localhost"

_ID_RE: dict[str, re.Pattern[str]] = {
    prefix.value: re.compile(rf"^{prefix.value}_{_SUFFIX_PATTERN}$") for prefix in IdPrefix
}


def encode_crockford(value: int, length: int = ID_SUFFIX_LENGTH) -> str:
    """Mã hoá số nguyên không âm thành `length` ký tự Crockford viết thường (đệm 0 bên trái)."""
    if value < 0:
        raise ValueError("value phải không âm")
    if value >= 32**length:
        raise ValueError(f"value quá lớn cho {length} ký tự base32")
    chars = []
    for _ in range(length):
        value, rem = divmod(value, 32)
        chars.append(CROCKFORD_ALPHABET[rem])
    return "".join(reversed(chars))


def new_id(prefix: IdPrefix | str) -> str:
    """ID ngẫu nhiên mới, ví dụ job_7k2m9qxa. Chưa kiểm trùng: dùng new_unique_id khi ghi CSDL."""
    prefix = IdPrefix(prefix)
    return f"{prefix.value}_{encode_crockford(secrets.randbits(ID_RANDOM_BITS))}"


def is_valid_id(value: object, prefix: IdPrefix | str) -> bool:
    """Đúng dạng tiền tố + 8 ký tự Crockford viết thường (usr_00000001 cũng hợp lệ)."""
    return isinstance(value, str) and _ID_RE[IdPrefix(prefix).value].fullmatch(value) is not None


def ensure_id(value: object, prefix: IdPrefix | str) -> str:
    """Trả lại value nếu đúng dạng, ngược lại ValueError (chặn path traversal khi dựng đường dẫn)."""
    if not is_valid_id(value, prefix):
        raise ValueError(f"ID không hợp lệ cho tiền tố {IdPrefix(prefix).value}: {value!r}")
    return value  # type: ignore[return-value]


def new_unique_id(prefix: IdPrefix | str, exists: Callable[[str], bool], *, attempts: int = 8) -> str:
    """Sinh ID mới, kiểm trùng bằng hàm `exists`; 40 bit nên trùng rất hiếm, thử tối đa `attempts` lần."""
    for _ in range(attempts):
        candidate = new_id(prefix)
        if not exists(candidate):
            return candidate
    raise RuntimeError(f"Không sinh được ID {IdPrefix(prefix).value}_ không trùng sau {attempts} lần thử")


# ---- Segment ----
_SEGMENT_ID_RE = re.compile(r"^seg_(\d{5,})$")


def segment_id(idx: int) -> str:
    """seg_ + idx đủ 5 chữ số: segment_id(12) == "seg_00012". idx đánh từ 1."""
    if idx < 1:
        raise ValueError("idx của segment đánh từ 1")
    return f"seg_{idx:05d}"


def parse_segment_id(value: str) -> int | None:
    """ "seg_00012" -> 12; sai dạng thì None (endpoint trả 404 SEGMENT_NOT_FOUND)."""
    match = _SEGMENT_ID_RE.fullmatch(value)
    if match is None:
        return None
    idx = int(match.group(1))
    if idx < 1 or segment_id(idx) != value:
        return None
    return idx


# ---- Speaker ----
_SPEAKER_LABEL_RE = re.compile(r"^SPK_(0|[1-9]\d{0,3})$")
_SPEAKER_ID_RE = re.compile(r"^spk_(0|[1-9]\d{0,3})$")


def is_speaker_label(value: object) -> bool:
    return isinstance(value, str) and _SPEAKER_LABEL_RE.fullmatch(value) is not None


def speaker_label_for_index(n: int) -> str:
    """Nhãn của nhân vật thứ n (đánh từ 0): SPK_0, SPK_1..."""
    if n < 0:
        raise ValueError("chỉ số nhân vật không âm")
    return f"SPK_{n}"


def speaker_id(label: str) -> str:
    """id API của nhân vật: label viết thường, "SPK_0" -> "spk_0"."""
    if not is_speaker_label(label):
        raise ValueError(f"label nhân vật không hợp lệ: {label!r}")
    return label.lower()


def parse_speaker_id(value: str) -> str | None:
    """ "spk_0" -> "SPK_0"; sai dạng thì None (endpoint trả 404 SPEAKER_NOT_FOUND)."""
    if _SPEAKER_ID_RE.fullmatch(value) is None:
        return None
    return value.upper()


# ---- MOS response_code ----
_RESPONSE_CODE_RE = re.compile(r"^([0-9A-Za-z]{4})-?([0-9A-Za-z]{4})$")
# Giải mã Crockford: i, l đọc là 1, o đọc là 0; u không có trong bảng chữ.
_CROCKFORD_DECODE = str.maketrans({"i": "1", "l": "1", "o": "0"})


def response_code(session_id: str) -> str:
    """mos_5q8w2e3r -> "5Q8W-2E3R"."""
    ensure_id(session_id, IdPrefix.MOS_SESSION)
    suffix = session_id.split("_", 1)[1].upper()
    return f"{suffix[:4]}-{suffix[4:]}"


def session_id_from_response_code(code: str) -> str | None:
    """ "5Q8W-2E3R", "5q8w2e3r" -> "mos_5q8w2e3r". Không phân biệt hoa thường, gạch nối tuỳ chọn.

    Sai dạng (không phải 4 ký tự, gạch nối, 4 ký tự) thì None để endpoint trả 400 VALIDATION_ERROR.
    """
    match = _RESPONSE_CODE_RE.fullmatch(code.strip())
    if match is None:
        return None
    suffix = (match.group(1) + match.group(2)).lower().translate(_CROCKFORD_DECODE)
    candidate = f"{IdPrefix.MOS_SESSION.value}_{suffix}"
    return candidate if is_valid_id(candidate, IdPrefix.MOS_SESSION) else None


# ---- Đơn mua và hoá đơn ----
ORDER_CODE_PREFIX = "GD-"
INVOICE_NO_PREFIX = "HĐ-"
_ORDER_CODE_RE = re.compile(r"^GD-(\d+)$")


def order_code(number: int) -> str:
    """Mã đơn hiện cho người dùng, số lấy từ sequence: order_code(10567) == "GD-10567"."""
    return f"{ORDER_CODE_PREFIX}{number}"


def invoice_no(number: int) -> str:
    """Số hoá đơn minh hoạ cùng số với mã đơn: invoice_no(10567) == "HĐ-10567"."""
    return f"{INVOICE_NO_PREFIX}{number}"


def order_number(code: str) -> int:
    """ "GD-10567" -> 10567."""
    match = _ORDER_CODE_RE.fullmatch(code)
    if match is None:
        raise ValueError(f"mã đơn không hợp lệ: {code!r}")
    return int(match.group(1))


def invoice_no_for_order_code(code: str) -> str:
    """ "GD-10567" -> "HĐ-10567"."""
    return invoice_no(order_number(code))


def simulated_provider_ref(order_id: str) -> str:
    """provider_ref của thanh toán thử: ord_3x7m2k9q -> "SIM-3X7M2K9Q"."""
    ensure_id(order_id, IdPrefix.ORDER)
    return "SIM-" + order_id.split("_", 1)[1].upper()
