#!/usr/bin/env python3
"""Sinh lại schemas/fixtures/text/vi_syllables.json từ bộ đếm âm tiết Python (dubcore.translate.budget).

Fixture là danh sách {"text", "normalized", "syllables"} dùng chung cho hai bên (docs/adr/0993):
dubcore/tests/test_translate_budget.py kiểm count_syllables và normalize_vi của Python khớp fixture,
web/src/shared/syllables.test.ts kiểm bản TypeScript (web/src/shared/syllables.ts) khớp cùng fixture, nên số
âm tiết trên trang Duyệt phụ đề luôn bằng số máy chủ tính.

Thêm câu mới: thêm {"text": "..."} vào CASES (hoặc vào cuối file JSON) rồi chạy

    source scripts/dev-env.sh && .venvs/core/bin/python scripts/gen_vi_syllables.py

Script giữ thứ tự, bỏ câu trùng, tính lại normalized và syllables cho mọi câu, ghi file .part rồi os.replace.
"""

from __future__ import annotations

import json
import os
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "schemas" / "fixtures" / "text" / "vi_syllables.json"

# Câu mẫu: tiếng Việt thường, số (tới hàng tỷ), số thập phân, dấu nghìn, số bắt đầu bằng 0, ngày giờ, đơn vị,
# tiền, viết tắt, số La Mã, thứ tự, khoảng, số âm, ký hiệu, tên riêng Latin, pinyin, chữ viết tắt, thán từ,
# chữ Hán còn sót, dấu câu, khoảng trắng lạ.
CASES: list[str] = [
    "",
    "...",
    "Sao giờ anh mới tới?",
    "Đường kẹt xe quá, xin lỗi nhé.",
    "Cả đêm qua anh đi đâu vậy?",
    "Ừ.",
    "Ừm, để tôi nghĩ đã…",
    "Người ta bảo: “Khuya rồi, về thôi!”",
    "Quốc gia, giường, khuỷu tay, nghiêng ngả.",
    "ANH ƠI, CHẠY ĐI!",
    "0", "1", "5", "10", "11", "14", "15", "19", "20", "21", "24", "25", "55", "100", "101", "105", "110",
    "115", "999", "1000", "1001", "1010", "1100", "2024", "10000", "65536", "100000", "999999", "1000000",
    "1000005", "1005000", "12345678", "1000000000", "2500000000", "123456789012",
    "1.000.000", "1,000,000", "1.500", "3,5", "2.5", "3,25", "3,05", "1.000,5",
    "0912", "007", "Gọi 0912345678 nhé!",
    "Có 19 người ở đó.",
    "Năm 2024 có 105 người.",
    "Tôi có 21 con mèo, 24 con chó và 15 con gà.",
    "Hẹn 8h30 ngày 12/10/2026 ở TP.HCM, giá 50.000đ (giảm 15%).",
    "Lúc 10:30 sáng", "Lúc 0:05", "Đúng 7:00 nhé", "Hẹn 23:59:30 nhé",
    "Hôm nay là thứ 4, mai thứ 1?",
    "Thế kỷ XXI rồi.", "Chương II", "Phần IV", "Thứ IIII",
    "Nhiệt độ -5°C, khoảng 10-15 km.",
    "Giá $100 hoặc 20 USD.", "Giá 9.99$", "Bán 50k một cái", "Lương 15tr một tháng",
    "Tốc độ 60km/h.", "Nặng 3,5 kg", "Cao 1m75", "Tôi 100% đồng ý", "giảm 10 - 20%",
    "Năm 2020-2021", "U23 thắng 3-0", "1/2 số tiền", "Hẹn ngày 2/9 nhé", "hôm 30/4", "30/4",
    "tháng 10/2026", "từ 1/5 đến 3/5", "Ko sao đâu, OK?", "Đc rồi", "táo, lê, v.v.",
    "GS. Nguyễn và TS. Lê", "PGS.TS. Trần đến rồi", "Tôi ở VN", "A & B", "2 x 3 = 6", "5người",
    "Email: an@vidub.vn", "Diện tích 120m2", "Nước sôi ở 100°C", "Chiều 3h nhé",
    "Steve", "Mike", "James", "Charles", "Moses", "Apple", "Sarah", "Eddie", "Harry", "Michael",
    "VisionQuest", "Microsoft", "Jean-Pierre", "Hello world", "Every day", "Queen",
    "Zhang", "Xiaoming", "Liang", "Huang", "Lão Trương và Tiểu Vương",
    "FBI", "CIA", "TV", "USA", "NASA", "VIP", "BBC",
    "don't", "I'm fine", "Rock’n’roll",
    "Hmm", "Shh!", "Tsk tsk",
    "你好", "Anh ấy nói 好 rồi đi.",
    "Xin\u00a0chào\u200b   bạn\t!",
    unicodedata.normalize("NFD", "Sao giờ anh mới tới?"),
    "snake_case_name",
    "Chào mừng tới VisionQuest 2026, phiên bản 3.0!",
]


def main() -> int:
    sys.path.insert(0, str(ROOT / "dubcore"))
    from dubcore.translate.budget import count_syllables
    from dubcore.tts.vi_normalize import normalize_vi

    texts = list(CASES)
    if FIXTURE.is_file():
        texts += [str(item["text"]) for item in json.loads(FIXTURE.read_text(encoding="utf-8"))]
    seen: set[str] = set()
    cases = []
    for text in texts:
        if text in seen:
            continue
        seen.add(text)
        cases.append({"text": text, "normalized": normalize_vi(text), "syllables": count_syllables(text)})
    body = json.dumps(cases, ensure_ascii=False, indent=1) + "\n"
    tmp = FIXTURE.with_name(FIXTURE.name + ".part")
    tmp.write_text(body, encoding="utf-8")
    os.replace(tmp, FIXTURE)
    print(f"{FIXTURE.relative_to(ROOT)}: {len(cases)} câu")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
