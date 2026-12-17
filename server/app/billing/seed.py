"""Seed gói credit và cài đặt giá từ configs/billing.yaml: python -m app.billing.seed.

Chỉ thêm gói chưa có (theo id hoặc tên), không sửa gói đã có; thêm dòng pricing_settings đầu tiên khi bảng
còn trống. API cũng tự chạy bước này lúc khởi động khi bảng credit_packs trống (ADR 0800).
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from app.billing.service import ensure_pricing_settings, seed_packs
from app.db.session import session_scope


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.billing.seed",
        description="Thêm gói credit và giá mặc định từ configs/billing.yaml.",
    )
    parser.parse_args(argv)
    with session_scope() as db:
        added = seed_packs(db, only_if_empty=False)
        pricing_added = ensure_pricing_settings(db)
    print(f"Đã thêm {added} gói credit" + (", thêm cài đặt giá mặc định." if pricing_added else "."))
    return 0


if __name__ == "__main__":
    sys.exit(main())
