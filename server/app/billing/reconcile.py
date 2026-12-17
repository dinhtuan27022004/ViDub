"""Đối soát sổ credit: python -m app.billing.reconcile --check|--fix (Luồng credit mục 13).

Chạy lúc worker khởi động, trong CI và sau seed. --check chỉ đọc, in từng sai lệch và trả mã thoát 1 nếu có;
--fix sửa những gì sửa được (khoản giữ treo, dòng chốt thiếu, số dư lệch sổ) trong một transaction rồi kiểm
lại, mã thoát 1 nếu vẫn còn sai lệch. Kiểm gì xem app.credits.reconcile. Không có màn đối soát trên web.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from app.credits.reconcile import Problem, check, fix
from app.db.session import session_scope


def _print(problems: Sequence[Problem], prefix: str) -> None:
    for problem in problems:
        mark = "" if problem.fixable else " (cần xử lý tay)"
        print(f"{prefix}[{problem.kind}] {problem.subject}: {problem.detail}{mark}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.billing.reconcile", description="Đối soát sổ credit với số dư và khoản giữ."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Chỉ kiểm, không sửa")
    mode.add_argument("--fix", action="store_true", help="Sửa sai lệch sửa được rồi kiểm lại")
    args = parser.parse_args(argv)

    if args.check:
        with session_scope() as db:
            problems = check(db)
        _print(problems, "")
        print(f"Đối soát: {len(problems)} sai lệch." if problems else "Đối soát: sổ credit khớp.")
        return 1 if problems else 0

    with session_scope() as db:
        report = fix(db)
    _print(report.fixed, "Đã sửa ")
    _print(report.problems, "Còn ")
    if report.ok:
        print(f"Đối soát: đã sửa {len(report.fixed)} sai lệch, sổ credit khớp.")
        return 0
    print(f"Đối soát: đã sửa {len(report.fixed)}, còn {len(report.problems)} sai lệch.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
