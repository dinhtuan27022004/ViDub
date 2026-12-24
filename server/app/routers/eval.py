"""Router eval: Đánh giá MOS (Hợp đồng API, Eval MOS).

Endpoint:
- AdminUser: GET /eval/mos/sets, GET /eval/mos/results, DELETE /admin/eval/mos/responses/{response_code};
- công khai: GET /eval/mos/sets/{set_id}/status, POST /eval/mos/sessions, GET /eval/mos/sessions/{session_id},
  POST /eval/mos/sessions/{session_id}/ratings, GET /eval/mos/items/{item_id}/audio.

Bộ khảo sát tạo bằng `python -m app.eval.build_mos_set`, đóng mở bằng `python -m app.eval.close_set`; web
không có API tạo bộ. Logic dùng chung nằm ở app.eval.mos. Response công khai không lộ tên hệ thống.
"""

from __future__ import annotations

import logging
import random
import secrets
from collections import defaultdict
from typing import Annotated

from fastapi import APIRouter, Query, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.admin.audit import audit
from app.auth.deps import AdminUser
from app.core import storage
from app.core.enums import AuditAction, MosSetStatus
from app.core.media import MIME_CSV, MIME_MP4, MIME_WAV, content_disposition, media_file_response
from app.core.request_context import client_ip
from app.core.timeutil import utcnow
from app.db.models import MosItem, MosRating, MosSet
from app.db.models import MosSession as MosSessionRow
from app.db.session import DbSession, get_for_update, unique_id
from app.errors import ApiError, validation_error
from app.eval import mos
from app.ids import IdPrefix, is_valid_id, response_code, session_id_from_response_code
from app.schemas.common import error_responses
from app.schemas.eval import (
    MosAudioKind,
    MosRatingsRequest,
    MosRatingsResponse,
    MosResults,
    MosResultsFormat,
    MosSession,
    MosSessionCreated,
    MosSessionCreateRequest,
    MosSetList,
    MosSetOut,
    MosSetPublicStatus,
)
from app.schemas.voices import file_responses

router = APIRouter(tags=["eval"])
logger = logging.getLogger(__name__)

MOS_MEDIA_CACHE = "private, max-age=3600"


def _load_set_or_400(db: Session, set_id: str, *, for_update: bool = False) -> MosSet:
    """set_id không tồn tại: 400 VALIDATION_ERROR (field set_id), theo mục mã trả về (ADR 0645)."""
    mos_set: MosSet | None = None
    if is_valid_id(set_id, IdPrefix.MOS_SET):
        mos_set = get_for_update(db, MosSet, set_id) if for_update else db.get(MosSet, set_id)
    if mos_set is None:
        # Ghi lại mã nhận được: người nghe mở link sai thì biết sai chỗ nào (cắt ngắn, bỏ ký tự điều khiển).
        logger.warning("Không có bộ khảo sát MOS set_id=%r", set_id[:64])
        raise validation_error([("set_id", "Không có bộ khảo sát này")])
    return mos_set


def _load_session(db: Session, session_id: str) -> MosSessionRow:
    """Phiên chấm; không có, sai dạng hoặc đã bị xoá: 404 MOS_SESSION_NOT_FOUND."""
    if not is_valid_id(session_id, IdPrefix.MOS_SESSION):
        raise ApiError("MOS_SESSION_NOT_FOUND")
    session = db.get(MosSessionRow, session_id)
    if session is None:
        raise ApiError("MOS_SESSION_NOT_FOUND")
    return session


# ---- Quản trị ----
@router.get(
    "/eval/mos/sets",
    response_model=MosSetList,
    summary="Liệt kê các bộ khảo sát MOS (đang mở hoặc đã đóng) đã tạo bằng script",
    responses=error_responses(401, 403),
)
def list_mos_sets(admin: AdminUser, db: DbSession) -> MosSetList:
    """Mới nhất trước. systems là các system khác nhau của mos_items; sentences là số câu nguồn khác nhau;
    raters là số phiên đã nộp ít nhất một điểm (người đã tham gia, docs/adr/0887-dem-nguoi-cham-mos.md);
    ratings là số mos_ratings; min_raters, target_raters từ min_respondents, target_respondents; link
    /eval/{set_id}. Chưa có bộ nào thì items rỗng."""
    sets = list(db.scalars(select(MosSet).order_by(MosSet.created_at.desc(), MosSet.id.desc())).all())
    set_ids = [mos_set.id for mos_set in sets]
    items_by_set: dict[str, list[MosItem]] = defaultdict(list)
    raters: dict[str, int] = {}
    ratings: dict[str, int] = {}
    if set_ids:
        for item in db.scalars(select(MosItem).where(MosItem.set_id.in_(set_ids))).all():
            items_by_set[item.set_id].append(item)
        for set_id, rater_count, rating_count in db.execute(
            select(MosSessionRow.set_id, func.count(func.distinct(MosRating.session_id)), func.count())
            .join(MosRating, MosRating.session_id == MosSessionRow.id)
            .where(MosSessionRow.set_id.in_(set_ids))
            .group_by(MosSessionRow.set_id)
        ).all():
            raters[set_id] = int(rater_count)
            ratings[set_id] = int(rating_count)
    result: list[MosSetOut] = []
    for mos_set in sets:
        items = items_by_set.get(mos_set.id, [])
        result.append(
            MosSetOut(
                id=mos_set.id,
                name=mos_set.name,
                status=mos_set.status,  # type: ignore[arg-type]
                main=mos_set.main,
                systems=mos.ordered_systems(item.system for item in items),
                sentences=len({mos.sentence_key(item) for item in items}),
                items=len(items),
                items_per_session=_items_per_session(mos_set, items),
                raters=raters.get(mos_set.id, 0),
                ratings=ratings.get(mos_set.id, 0),
                min_raters=mos_set.min_respondents,
                target_raters=mos_set.target_respondents,
                link=f"/eval/{mos_set.id}",
                created_at=mos_set.created_at,
                closed_at=mos_set.closed_at,
            )
        )
    return MosSetList(items=result)


@router.get(
    "/eval/mos/results",
    response_model=MosResults,
    summary="Tổng hợp điểm MOS theo từng hệ thống của một bộ, kèm khoảng tin cậy 95%",
    responses={
        200: {
            "description": "JSON (format=json) hoặc bảng CSV (format=csv, Content-Disposition: attachment; "
            'filename="mos_{set_id}.csv")',
            "content": {MIME_CSV.split(";")[0]: {"schema": {"type": "string"}}},
        },
        **error_responses(400, 401, 403),
    },
)
def get_mos_results(
    admin: AdminUser,
    db: DbSession,
    set_id: Annotated[str, Query(description="ID bộ khảo sát, ví dụ set_4m8q2x7c")],
    format: Annotated[MosResultsFormat, Query(description="json (mặc định) hoặc csv")] = "json",
) -> MosResults | Response:
    """set_id không tồn tại: 400 VALIDATION_ERROR (field set_id). ci95 = 1.96 × độ lệch chuẩn / √n, n là số
    phiếu của hệ thống; similarity của human_ref là null; sync null với hệ thống không có bài kèm video;
    enough_raters = raters ≥ min_raters (min_raters null thì true). format=csv: text/csv; charset=utf-8
    với cột MOS_RESULTS_CSV_COLUMNS, ô null để trống. Tính lại mỗi lần gọi
    (app.eval.mos.aggregate_results)."""
    mos_set = _load_set_or_400(db, set_id)
    results = mos.aggregate_results(db, mos_set)
    if format == "csv":
        return Response(
            content=mos.results_csv(results).encode("utf-8"),
            media_type=MIME_CSV,
            headers={"Content-Disposition": content_disposition(f"mos_{mos_set.id}.csv", "attachment")},
        )
    return results


@router.delete(
    "/admin/eval/mos/responses/{response_code}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Xoá một lượt trả lời khảo sát theo mã người nghe gửi (ví dụ 5Q8W-2E3R)",
    responses=error_responses(400, 401, 403, 404),
)
def delete_mos_response(response_code: str, request: Request, admin: AdminUser, db: DbSession) -> Response:
    """Mã không phân biệt hoa thường, nhận cả dạng không gạch nối; sai dạng (4 ký tự, gạch nối, 4 ký tự):
    400 VALIDATION_ERROR (field response_code). Đổi sang mos_xxxxxxxx bằng
    app.ids.session_id_from_response_code, xoá dòng mos_sessions trong một transaction (mos_ratings xoá theo
    CASCADE) và ghi admin_audit_log action mos.response_delete chỉ với mã và số điểm đã xoá. Không có:
    404 MOS_SESSION_NOT_FOUND. 204 không có body."""
    session_id = session_id_from_response_code(response_code)
    if session_id is None:
        raise validation_error(
            [("response_code", "Mã lượt trả lời có dạng 4 ký tự, gạch nối, 4 ký tự (ví dụ 5Q8W-2E3R)")]
        )
    deleted = mos.delete_session(db, session_id)
    if deleted is None:
        raise ApiError("MOS_SESSION_NOT_FOUND")
    audit(
        db,
        admin,
        AuditAction.MOS_RESPONSE_DELETE,
        None,
        {"response_code": deleted.response_code, "ratings_deleted": deleted.ratings_deleted},
        None,
        None,
        target=deleted.response_code,
        ip=client_ip(request),
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---- Công khai ----
@router.get(
    "/eval/mos/sets/{set_id}/status",
    response_model=MosSetPublicStatus,
    summary="Kiểm tra link khảo sát: bộ có tồn tại không và đang mở hay đã đóng",
    responses=error_responses(400),
)
def get_mos_set_status(set_id: str, db: DbSession) -> MosSetPublicStatus:
    """Trang /eval/{set_id} gọi ngay khi mở để báo link sai trước khi người nghe bấm Bắt đầu. set_id không tồn
    tại: 400 VALIDATION_ERROR (field set_id), như POST /eval/mos/sessions (ADR 0645)."""
    mos_set = _load_set_or_400(db, set_id)
    return MosSetPublicStatus(set_id=mos_set.id, status=mos_set.status)  # type: ignore[arg-type]


@router.post(
    "/eval/mos/sessions",
    status_code=status.HTTP_201_CREATED,
    response_model=MosSessionCreated,
    summary="Tạo phiên chấm cho một người nghe và nhận các bài nghe đã xáo trộn cùng mã lượt trả lời",
    responses=error_responses(400, 409),
)
def create_mos_session(body: MosSessionCreateRequest, response: Response, db: DbSession) -> MosSessionCreated:
    """set_id không tồn tại: 400 VALIDATION_ERROR (field set_id); bộ đã đóng: 409 MOS_SET_CLOSED. Chia bài
    theo hình vuông Latin (mỗi câu một lần, mỗi hệ thống items_per_session / số hệ thống bài) với thứ tự xáo
    riêng, lưu mos_sessions.item_order; response_code là 8 ký tự sau mos_ viết hoa tách đôi. Chỉ lưu biệt
    danh. 201 kèm header Location: /api/v1/eval/mos/sessions/{session_id}."""
    mos_set = _load_set_or_400(db, body.set_id, for_update=True)
    if mos_set.status != MosSetStatus.OPEN:
        raise ApiError("MOS_SET_CLOSED")
    items = list(db.scalars(select(MosItem).where(MosItem.set_id == mos_set.id)).all())
    session_index = int(
        db.scalar(select(func.count()).select_from(MosSessionRow).where(MosSessionRow.set_id == mos_set.id))
        or 0
    )
    order = mos.assign_items(
        items,
        session_index=session_index,
        items_per_session=_items_per_session(mos_set, items),
        rng=random.Random(secrets.randbits(64)),
    )
    session_id = unique_id(db, MosSessionRow)
    session = MosSessionRow(
        id=session_id,
        set_id=mos_set.id,
        response_code=response_code(session_id),
        rater_name=body.rater_name,
        item_order=order,
        created_at=utcnow(),
    )
    db.add(session)
    db.flush()
    created = MosSessionCreated(
        session_id=session.id,
        response_code=session.response_code,
        set_id=mos_set.id,
        criteria=mos.set_criteria(mos_set),
        items=mos.session_items(db, session),
        total=len(order),
        rated_item_ids=[],
    )
    db.commit()
    response.headers["Location"] = f"/api/v1/eval/mos/sessions/{session_id}"
    return created


@router.get(
    "/eval/mos/sessions/{session_id}",
    response_model=MosSession,
    summary="Mở lại một phiên chấm để biết bài nào đã chấm và làm tiếp",
    responses=error_responses(404),
)
def get_mos_session(session_id: str, db: DbSession) -> MosSession:
    """200 kể cả khi bộ đã đóng. Không trả điểm đã chấm, chỉ rated_item_ids. Không có phiên hoặc đã bị xoá
    theo mã lượt trả lời: 404 MOS_SESSION_NOT_FOUND."""
    session = _load_session(db, session_id)
    mos_set = db.get(MosSet, session.set_id)
    if mos_set is None:
        raise ApiError("MOS_SESSION_NOT_FOUND")
    return MosSession(
        session_id=session.id,
        response_code=session.response_code,
        set_id=session.set_id,
        rater_name=session.rater_name,
        criteria=mos.set_criteria(mos_set),
        items=mos.session_items(db, session),
        total=len(session.item_order or []),
        rated_item_ids=mos.rated_item_ids(db, session),
    )


@router.post(
    "/eval/mos/sessions/{session_id}/ratings",
    response_model=MosRatingsResponse,
    summary="Nộp điểm cho một hoặc nhiều bài nghe trong phiên",
    responses=error_responses(400, 404),
)
def submit_mos_ratings(session_id: str, body: MosRatingsRequest, db: DbSession) -> MosRatingsResponse:
    """Phiên không có: 404 MOS_SESSION_NOT_FOUND. item_id không thuộc phiên, sync khác null ở bài không có
    video hoặc thiếu sync ở bài có video: 400 VALIDATION_ERROR (field ratings[i].item_id, ratings[i].sync).
    Ghi theo khoá (session_id, item_id) bằng INSERT ... ON CONFLICT DO UPDATE nên nộp lại ghi đè. Bộ đã
    đóng vẫn nhận điểm của phiên đã tạo."""
    session = _load_session(db, session_id)
    allowed = {str(item_id) for item_id in session.item_order or []}
    wanted = [rating.item_id for rating in body.ratings]
    items = {
        item.id: item
        for item in db.scalars(
            select(MosItem).where(MosItem.id.in_(wanted), MosItem.set_id == session.set_id)
        ).all()
    }
    issues: list[tuple[str, str]] = []
    for index, rating in enumerate(body.ratings):
        item = items.get(rating.item_id)
        if item is None or rating.item_id not in allowed:
            issues.append((f"ratings[{index}].item_id", "Bài nghe không thuộc phiên này"))
            continue
        if item.video_path is None and rating.sync is not None:
            issues.append((f"ratings[{index}].sync", "Bài không có video nên sync phải là null"))
        elif item.video_path is not None and rating.sync is None:
            issues.append((f"ratings[{index}].sync", "Bài có video nên cần chấm sync"))
    if issues:
        raise validation_error(issues)
    now = utcnow()
    rows = [
        {
            "session_id": session.id,
            "item_id": rating.item_id,
            "naturalness": rating.naturalness,
            "similarity": rating.similarity,
            "sync": rating.sync,
            "comment": rating.comment,
            "created_at": now,
        }
        for rating in body.ratings
    ]
    stmt = pg_insert(MosRating).values(rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=[MosRating.session_id, MosRating.item_id],
        set_={
            "naturalness": stmt.excluded.naturalness,
            "similarity": stmt.excluded.similarity,
            "sync": stmt.excluded.sync,
            "comment": stmt.excluded.comment,
            "created_at": stmt.excluded.created_at,
        },
    )
    db.execute(stmt)
    rated = int(
        db.scalar(
            select(func.count())
            .select_from(MosRating)
            .where(MosRating.session_id == session.id, MosRating.item_id.in_(allowed))
        )
        or 0
    )
    db.commit()
    return MosRatingsResponse(
        session_id=session_id, saved=len(rows), rated=rated, remaining=max(0, len(allowed) - rated)
    )


@router.get(
    "/eval/mos/items/{item_id}/audio",
    response_class=Response,
    summary="Phát audio bài nghe, mẫu tham chiếu hoặc clip video trong phạm vi một phiên chấm",
    responses={**file_responses(MIME_WAV, MIME_MP4), **error_responses(400, 404)},
)
def get_mos_item_audio(
    item_id: str,
    request: Request,
    db: DbSession,
    session: Annotated[str, Query(description="ID phiên chấm, ví dụ mos_5q8w2e3r")],
    kind: Annotated[MosAudioKind, Query(description="sample (mặc định), reference hoặc video")] = "sample",
) -> Response:
    """Phiên không có: 404 MOS_SESSION_NOT_FOUND; bài không thuộc item_order của phiên hoặc không có file cho
    kind (video_path NULL): 404 OUTPUT_NOT_FOUND. File ở /data/eval/mos/{set_id}/ (đã chuẩn hoá -16 LUFS);
    audio/wav hoặc video/mp4 (kind=video), Cache-Control: private, max-age=3600, Content-Disposition inline;
    filename="{item_id}.wav" (hoặc .mp4). Header và tên file không chứa tên hệ thống."""
    if not is_valid_id(session, IdPrefix.MOS_SESSION):
        raise ApiError("MOS_SESSION_NOT_FOUND")
    row = db.get(MosSessionRow, session)
    if row is None:
        raise ApiError("MOS_SESSION_NOT_FOUND")
    if item_id not in {str(value) for value in row.item_order or []}:
        raise ApiError("OUTPUT_NOT_FOUND")
    item = db.get(MosItem, item_id)
    if item is None or item.set_id != row.set_id:
        raise ApiError("OUTPUT_NOT_FOUND")
    rel = {"sample": item.audio_path, "reference": item.reference_path, "video": item.video_path}[kind]
    if not rel:
        raise ApiError("OUTPUT_NOT_FOUND")
    try:
        path = storage.resolve_in_data(rel)
    except ValueError:
        raise ApiError("OUTPUT_NOT_FOUND") from None
    is_video = kind == "video"
    return media_file_response(
        request,
        path,
        media_type=MIME_MP4 if is_video else MIME_WAV,
        filename=f"{item.id}.mp4" if is_video else f"{item.id}.wav",
        disposition="inline",
        cache_control=MOS_MEDIA_CACHE,
    )


def _items_per_session(mos_set: MosSet, items: list[MosItem]) -> int:
    """Số bài mỗi phiên: bằng số câu nguồn của bộ (hình vuông Latin, mỗi câu một lần mỗi phiên)."""
    return len({mos.sentence_key(item) for item in items})
