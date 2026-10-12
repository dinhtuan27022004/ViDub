"""Xoá một lượt trả lời MOS khi không có web: python -m app.eval.delete_session <session_id|response_code>

Nhận mos_5q8w2e3r hoặc mã 5Q8W-2E3R (không phân biệt hoa thường, gạch nối tuỳ chọn). Xoá dòng mos_sessions
(mos_ratings xoá theo CASCADE) bằng app.eval.mos.delete_session trong một transaction và ghi admin_audit_log
action mos.response_delete với actor là tài khoản hệ thống, chỉ kèm mã và số điểm đã xoá. Không có: in lỗi,
mã thoát 1.
"""

from __future__ import annotations

import argparse

from app.admin.audit import audit
from app.core.enums import AuditAction
from app.db.models import User
from app.db.session import session_scope
from app.eval import mos
from app.ids import SYSTEM_USER_ID, IdPrefix, is_valid_id, session_id_from_response_code
from app.users._common import ScriptError, run


def resolve_session_id(value: str) -> str | None:
    """mos_xxxxxxxx giữ nguyên nếu đúng dạng; mã lượt trả lời đổi bằng app.ids.session_id_from_response_code;
    sai dạng thì None."""
    text = value.strip()
    if is_valid_id(text.lower(), IdPrefix.MOS_SESSION):
        return text.lower()
    return session_id_from_response_code(text)


def delete_session_cli(value: str) -> int:
    """Xoá và in “Đã xoá phiên mos_… (n điểm)”; trả mã thoát 0, hoặc 1 khi không có phiên hay sai dạng."""
    session_id = resolve_session_id(value)
    if session_id is None:
        print(f"Lỗi: {value!r} không phải session_id (mos_xxxxxxxx) hay mã lượt trả lời (5Q8W-2E3R).")
        return 1
    with session_scope() as db:
        actor = db.get(User, SYSTEM_USER_ID)
        if actor is None:
            raise ScriptError("Không có tài khoản hệ thống usr_00000001 (chưa chạy migration?).")
        deleted = mos.delete_session(db, session_id)
        if deleted is None:
            print(f"Lỗi: không có phiên {session_id} (có thể đã bị xoá).")
            return 1
        audit(
            db,
            actor,
            AuditAction.MOS_RESPONSE_DELETE,
            None,
            {"response_code": deleted.response_code, "ratings_deleted": deleted.ratings_deleted},
            None,
            None,
            target=deleted.response_code,
        )
    print(f"Đã xoá phiên {deleted.session_id} ({deleted.ratings_deleted} điểm)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.eval.delete_session",
        description="Xoá một phiên chấm MOS cùng mọi điểm và nhận xét của phiên.",
    )
    parser.add_argument("session", help="session_id (mos_5q8w2e3r) hoặc mã lượt trả lời (5Q8W-2E3R)")
    args = parser.parse_args(argv)
    return delete_session_cli(args.session)


if __name__ == "__main__":
    raise SystemExit(run(main))
