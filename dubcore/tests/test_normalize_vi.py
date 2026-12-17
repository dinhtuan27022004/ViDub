"""normalize_vi (dubcore.tts.vi_normalize): số, ngày giờ, đơn vị, viết tắt thành chữ; NFC; luỹ đẳng."""

from __future__ import annotations

import unicodedata

import pytest

from dubcore.tts.vi_normalize import normalize_vi, read_number, read_numeral, read_ordinal, roman_to_int


@pytest.mark.parametrize(
    ("n", "words"),
    [
        (0, "không"),
        (1, "một"),
        (5, "năm"),
        (10, "mười"),
        (11, "mười một"),
        (14, "mười bốn"),
        (15, "mười lăm"),
        (20, "hai mươi"),
        (21, "hai mươi mốt"),
        (24, "hai mươi tư"),
        (25, "hai mươi lăm"),
        (55, "năm mươi lăm"),
        (100, "một trăm"),
        (101, "một trăm linh một"),
        (104, "một trăm linh bốn"),
        (105, "một trăm linh năm"),
        (110, "một trăm mười"),
        (115, "một trăm mười lăm"),
        (1000, "một nghìn"),
        (1001, "một nghìn không trăm linh một"),
        (1010, "một nghìn không trăm mười"),
        (1100, "một nghìn một trăm"),
        (2024, "hai nghìn không trăm hai mươi tư"),
        (10000, "mười nghìn"),
        (1_000_000, "một triệu"),
        (1_000_005, "một triệu không trăm linh năm"),
        (1_005_000, "một triệu không trăm linh năm nghìn"),
        (1_000_000_000, "một tỷ"),
        (2_500_000_000, "hai tỷ năm trăm triệu"),
        (-5, "âm năm"),
    ],
)
def test_read_number(n: int, words: str) -> None:
    assert read_number(n) == words


@pytest.mark.parametrize(
    ("token", "words"),
    [
        ("1.000.000", "một triệu"),
        ("1,000,000", "một triệu"),
        ("1.500", "một nghìn năm trăm"),
        ("3,5", "ba phẩy năm"),
        ("2.5", "hai phẩy năm"),
        ("3,25", "ba phẩy hai mươi lăm"),
        ("3,05", "ba phẩy không năm"),
        ("0912", "không chín một hai"),
        ("007", "không không bảy"),
        ("1.000,5", "một nghìn phẩy năm"),
    ],
)
def test_read_numeral(token: str, words: str) -> None:
    assert read_numeral(token) == words


def test_ordinal_and_roman() -> None:
    assert read_ordinal(1) == "nhất" and read_ordinal(4) == "tư" and read_ordinal(2) == "hai"
    assert roman_to_int("XXI") == 21 and roman_to_int("IV") == 4 and roman_to_int("MCMXCIX") == 1999
    assert roman_to_int("IIII") is None and roman_to_int("ABC") is None and roman_to_int("") is None


@pytest.mark.parametrize(
    ("src", "expected"),
    [
        (
            "Hẹn 8h30 ngày 12/10/2026 ở TP.HCM, giá 50.000đ (giảm 15%).",
            "Hẹn tám giờ ba mươi ngày mười hai tháng mười năm hai nghìn không trăm hai mươi sáu ở thành phố "
            "Hồ Chí Minh, giá năm mươi nghìn đồng (giảm mười lăm phần trăm).",
        ),
        (
            "Tôi có 21 con mèo, 24 con chó và 15 con gà.",
            "Tôi có hai mươi mốt con mèo, hai mươi tư con chó và mười lăm con gà.",
        ),
        ("Năm 2024 có 105 người.", "Năm hai nghìn không trăm hai mươi tư có một trăm linh năm người."),
        ("Lúc 10:30 sáng", "Lúc mười giờ ba mươi phút sáng"),
        ("Lúc 0:05", "Lúc không giờ năm phút"),
        ("Đúng 7:00 nhé", "Đúng bảy giờ nhé"),
        ("Hôm nay là thứ 4, mai thứ 1?", "Hôm nay là thứ tư, mai thứ nhất?"),
        ("Thế kỷ XXI rồi.", "Thế kỷ hai mươi mốt rồi."),
        ("Chương II", "Chương hai"),
        ("Nhiệt độ -5°C, khoảng 10-15 km.", "Nhiệt độ âm năm độ C, khoảng mười đến mười lăm ki lô mét."),
        ("Giá $100 hoặc 20 USD.", "Giá một trăm đô la hoặc hai mươi đô la."),
        ("Giá 9.99$", "Giá chín phẩy chín mươi chín đô la"),
        ("Bán 50k một cái", "Bán năm mươi nghìn một cái"),
        ("Tốc độ 60km/h.", "Tốc độ sáu mươi ki lô mét trên giờ."),
        ("Nặng 3,5 kg", "Nặng ba phẩy năm ki lô gam"),
        ("Cao 1m75", "Cao một mét bảy mươi lăm"),
        ("Tôi 100% đồng ý", "Tôi một trăm phần trăm đồng ý"),
        ("giảm 10 - 20%", "giảm mười đến hai mươi phần trăm"),
        ("Năm 2020-2021", "Năm hai nghìn không trăm hai mươi đến hai nghìn không trăm hai mươi mốt"),
        ("U23 thắng 3-0", "U hai mươi ba thắng ba không"),
        ("1/2 số tiền", "một phần hai số tiền"),
        ("Hẹn ngày 2/9 nhé", "Hẹn ngày hai tháng chín nhé"),
        ("hôm 30/4", "hôm ba mươi tháng tư"),
        ("30/4", "ngày ba mươi tháng tư"),
        ("tháng 10/2026", "tháng mười năm hai nghìn không trăm hai mươi sáu"),
        ("từ 1/5 đến 3/5", "từ ngày một tháng năm đến ngày ba tháng năm"),
        ("Gọi 0912345678 nhé!", "Gọi không chín một hai ba bốn năm sáu bảy tám nhé!"),
        ("Ko sao đâu, OK?", "Không sao đâu, ô kê?"),
        ("Đc rồi", "Được rồi"),
        ("táo, lê, v.v.", "táo, lê, vân vân"),
        ("GS. Nguyễn và TS. Lê", "giáo sư Nguyễn và tiến sĩ Lê"),
        ("Tôi ở VN", "Tôi ở Việt Nam"),
        ("A & B", "A và B"),
        ("2 x 3 = 6", "hai nhân ba bằng sáu"),
        ("5người", "năm người"),
        ("Ừ.", "Ừ."),
        ("...", "..."),
        ("", ""),
    ],
)
def test_normalize_sentences(src: str, expected: str) -> None:
    assert normalize_vi(src) == expected


def test_idempotent_on_many_inputs() -> None:
    samples = [
        "Hẹn 8h30 ngày 12/10/2026 ở TP.HCM, giá 50.000đ (giảm 15%).",
        "Thế kỷ XX, thứ 4, 3-0",
        "Cao 1m8, nặng 70kg, chạy 10km trong 45 phút",
        "Số 007 gọi 0912 345 678",
        "1,000,000 dollars",
        "Ko đc đâu OK",
        "2 x 3 = 6 & 4 + 4",
        "Nhiệt độ -5°C",
    ]
    for s in samples:
        once = normalize_vi(s)
        assert normalize_vi(once) == once
        assert not any(ch.isdigit() for ch in once), once


def test_nfc_and_whitespace() -> None:
    decomposed = unicodedata.normalize("NFD", "Sao giờ anh mới tới?")
    assert decomposed != "Sao giờ anh mới tới?"
    assert normalize_vi(decomposed) == "Sao giờ anh mới tới?"
    assert normalize_vi("  Xin\u00a0chào\u200b   bạn\t!  ") == "Xin chào bạn!"


def test_words_and_case_untouched() -> None:
    text = "Lão Trương nói: “Anh đến muộn quá!”"
    assert normalize_vi(text) == text
    assert normalize_vi("ánh sáng và thanh âm") == "ánh sáng và thanh âm"


def test_estimate_speech_seconds_uses_normalized_syllables() -> None:
    from dubcore.core.audio_utils import estimate_speech_seconds

    # "21 con" -> "hai mươi mốt con": 4 âm tiết × 0,25 giây.
    assert estimate_speech_seconds("21 con", 0.25, normalize=normalize_vi) == pytest.approx(1.0)
    assert estimate_speech_seconds("Ừ.", 0.22, normalize=normalize_vi) == pytest.approx(0.3)  # min_s


@pytest.mark.parametrize(
    ("src", "expected"),
    [
        ("Hoà bình", "Hòa bình"),
        ("khoẻ không, Thuỷ?", "khỏe không, Thủy?"),
        ("tuỳ ý, huỷ bỏ, uỷ ban, thuý", "tùy ý, hủy bỏ, ủy ban, thúy"),
        ("HOÀ", "HÒA"),
        ("hòa, khỏe, thủy", "hòa, khỏe, thủy"),            # đã đúng kiểu cũ
        ("quý, quỳ, quỷ", "quý, quỳ, quỷ"),                 # qu + y không phải vần uy
        ("hoàn toàn, khuyết, khuya, hoạch", "hoàn toàn, khuyết, khuya, hoạch"),   # có âm cuối hoặc vần khác
    ],
)
def test_old_style_tone_placement(src: str, expected: str) -> None:
    """Dữ liệu fine-tune (PhoAudiobook) chỉ có kiểu cũ: dấu thanh của oa/oe/uy cuối âm tiết ở nguyên âm đầu
    (docs/adr/1027)."""
    assert normalize_vi(src) == expected
    assert normalize_vi(expected) == expected
