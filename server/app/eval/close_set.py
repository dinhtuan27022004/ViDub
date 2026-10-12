"""Đóng hoặc mở lại bộ khảo sát MOS: python -m app.eval.close_set <set_id> [--reopen]

Đóng: status closed, closed_at = now (bộ không nhận người nghe mới, phiên đang làm vẫn nộp được). --reopen:
status open, closed_at NULL. Không có bộ: in lỗi, mã thoát 1.
"""

from __future__ import annotations

import argparse

from app.core.enums import MosSetStatus
from app.core.timeutil import utcnow
from app.db.models import MosSet
from app.db.session import get_for_update, session_scope
from app.ids import IdPrefix, is_valid_id
from app.users._common import run


def set_status(set_id: str, *, reopen: bool) -> int:
    """Đổi trạng thái trong một transaction, in kết quả; trả mã thoát 0 hoặc 1."""
    if not is_valid_id(set_id, IdPrefix.MOS_SET):
        print(f"Lỗi: {set_id!r} không phải ID bộ khảo sát (set_xxxxxxxx).")
        return 1
    with session_scope() as db:
        mos_set = get_for_update(db, MosSet, set_id)
        if mos_set is None:
            print(f"Lỗi: không có bộ {set_id}.")
            return 1
        if reopen:
            mos_set.status = MosSetStatus.OPEN.value
            mos_set.closed_at = None
            message = f"Đã mở lại bộ {set_id}: link /eval/{set_id} nhận người nghe mới."
        else:
            mos_set.status = MosSetStatus.CLOSED.value
            mos_set.closed_at = mos_set.closed_at or utcnow()
            message = f"Đã đóng bộ {set_id}: không nhận người nghe mới, phiên đang làm vẫn nộp được."
    print(message)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.eval.close_set", description="Đóng hoặc mở lại bộ MOS."
    )
    parser.add_argument("set_id", help="ID bộ, ví dụ set_4m8q2x7c")
    parser.add_argument("--reopen", action="store_true", help="Mở lại bộ đã đóng")
    args = parser.parse_args(argv)
    return set_status(args.set_id, reopen=args.reopen)


if __name__ == "__main__":
    raise SystemExit(run(main))
