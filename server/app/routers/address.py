"""Router address: Ma trận xưng hô.

Endpoint dưới /jobs/{job_id}/address-matrix: GET, PUT, POST approve (CurrentUser, OwnedJob).

Ma trận chỉ có sau POST speakers/confirm (trước đó 404 ADDRESS_MATRIX_NOT_FOUND). PUT và approve gửi version
đã đọc; lệch thì 409 VERSION_CONFLICT với details.current là ma trận hiện tại (AddressMatrix).

CSDL lưu nhãn SPK_n (cells[].from/to, self_terms); API dùng spk_n (app.core.review đổi qua lại). PUT khoá dòng
jobs rồi dòng job_address_matrix; approve giao cho orchestrator (nơi duy nhất đổi jobs.status).
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, status
from sqlalchemy.orm import Session

from app.auth.deps import CurrentUser, OwnedJob
from app.core import events, orchestrator
from app.core.address_gender import USER_GENDER_KEY, swap_gender_term
from app.core.enums import MatrixStatus
from app.core.review import (
    ADDRESSEE_ALL,
    DEFAULT_SELF_TERM,
    bump_data_version,
    ensure_speakers_editable,
    job_speakers,
    mark_translation_stale,
    matrix_cells,
    matrix_out,
    segment_event_payload,
    segments_of_pairs,
    segments_out,
    speaker_payload,
    stored_cell,
    to_label,
    translate_done,
)
from app.db.models import Job, JobAddressMatrix, Speaker
from app.db.session import DbSession, get_for_update, lock_job
from app.errors import ApiError, validation_error
from app.ids import parse_speaker_id, segment_id
from app.ids import speaker_id as api_speaker_id
from app.schemas.address import (
    AddressApproveQueued,
    AddressApproveRequest,
    AddressApproveResponse,
    AddressApproveRetranslate,
    AddressMatrix,
    AddressMatrixSaved,
    AddressMatrixUpdate,
)
from app.schemas.common import error_responses

router = APIRouter(tags=["address"])
logger = logging.getLogger(__name__)


def _matrix(db: Session, job: Job, *, for_update: bool = False) -> JobAddressMatrix:
    matrix = get_for_update(db, JobAddressMatrix, job.id) if for_update else db.get(JobAddressMatrix, job.id)
    if matrix is None:
        raise ApiError("ADDRESS_MATRIX_NOT_FOUND")
    return matrix


@router.get(
    "/jobs/{job_id}/address-matrix",
    response_model=AddressMatrix,
    response_model_by_alias=True,
    summary="Đọc ma trận xưng hô: người nói, người nghe, từ gọi, tự xưng và số câu của từng cặp",
    responses=error_responses(401, 404),
)
def get_address_matrix(job: OwnedJob, db: DbSession) -> AddressMatrix:
    """status suggesting khi address_suggest chưa xong (cells rỗng), ready khi đã có gợi ý. cells gồm mọi cặp
    (from, to) giữa các nhân vật cộng cột to "all"; ô line_count 0 vẫn có mặt (line_count đếm từ câu hiện
    tại). 404 ADDRESS_MATRIX_NOT_FOUND."""
    return matrix_out(db, job, _matrix(db, job))


@router.put(
    "/jobs/{job_id}/address-matrix",
    response_model=AddressMatrixSaved,
    response_model_by_alias=True,
    summary="Lưu từ gọi của các ô và từ tự xưng; job đã dịch thì đánh dấu câu cần dịch lại",
    responses=error_responses(400, 401, 404, 409),
)
def put_address_matrix(job: OwnedJob, db: DbSession, body: AddressMatrixUpdate) -> AddressMatrixSaved:
    """Lưu ngay, không tạo task: version tăng, phát address_matrix.updated. from hoặc to không thuộc nhân vật
    của job: 400 VALIDATION_ERROR. 409 VERSION_CONFLICT (details.current), TASK_ALREADY_PENDING (status
    suggesting), JOB_NOT_REVIEWABLE (queued, running), JOB_ARCHIVED. Job đã qua translate: câu của cặp có từ
    gọi đổi và mọi câu của người nói có tự xưng đổi được đặt translation.stale=true (stale_segments).

    genders (docs/adr/1036) áp trước: ghi relation.gender, speakers.gender và story.characters của nhân
    vật, đổi từ người khác gọi nhân vật đó và từ tự xưng (cả bản gợi ý) theo giới tính mới; ô và self_terms
    gửi cùng body áp sau nên ghi đè được kết quả đổi."""
    locked = lock_job(db, job.id)
    if locked is None:
        raise ApiError("JOB_NOT_FOUND")
    job = locked
    matrix = _matrix(db, job, for_update=True)
    ensure_speakers_editable(job)
    if matrix.status == MatrixStatus.SUGGESTING.value:
        details = {"task_ids": [matrix.suggest_task_id]} if matrix.suggest_task_id else {}
        raise ApiError("TASK_ALREADY_PENDING", details=details)
    if body.version != matrix.version:
        snapshot = matrix_out(db, job, matrix).model_dump(mode="json", by_alias=True)
        raise ApiError("VERSION_CONFLICT", details={"current": snapshot})

    speakers = job_speakers(db, job.id)
    labels = {sp.label for sp in speakers}
    issues: list[tuple[str, str]] = []
    for key in body.self_terms:
        if parse_speaker_id(key) not in labels:
            issues.append((f"self_terms.{key}", "nhân vật không thuộc job"))
    for key in body.genders:
        if parse_speaker_id(key) not in labels:
            issues.append((f"genders.{key}", "nhân vật không thuộc job"))
    for n, cell in enumerate(body.cells):
        if parse_speaker_id(cell.from_) not in labels:
            issues.append((f"cells[{n}].from", "nhân vật không thuộc job"))
        if cell.to != ADDRESSEE_ALL and parse_speaker_id(cell.to) not in labels:
            issues.append((f"cells[{n}].to", "nhân vật không thuộc job"))
    if issues:
        raise validation_error(issues)

    # Trạng thái hiện tại của mọi ô (đã chuẩn hoá theo nhân vật hiện có) -> bản lưu mới.
    current_cells = {
        (to_label(cell.from_), to_label(cell.to)): cell for cell in matrix_cells(db, job, matrix, speakers)
    }
    before_terms = {key: cell.term for key, cell in current_cells.items()}
    self_terms = {
        str(to_label(key)): str(value)
        for key, value in (matrix.self_terms or {}).items()
        if to_label(key) not in (None, ADDRESSEE_ALL)
    }
    before_self = dict(self_terms)
    suggested_self = {str(k): str(v) for k, v in (matrix.suggested_self_terms or {}).items()}

    # Giới tính trước: đổi từ gọi nhân vật đó và từ tự xưng của nhân vật đó theo giới tính mới.
    by_label = {sp.label: sp for sp in speakers}
    regendered: list[Speaker] = []
    for key, gender in body.genders.items():
        sp = by_label[str(parse_speaker_id(key))]
        relation = dict(sp.relation or {})
        if relation.get("gender") == gender:
            if not relation.get(USER_GENDER_KEY):  # xác nhận giới tính máy đoán: giữ, không đổi từ gọi
                sp.relation = {**relation, USER_GENDER_KEY: True}
            continue
        relation["gender"] = gender
        relation[USER_GENDER_KEY] = True  # address_suggest chạy lại không đoán đè (dubcore giữ cờ này)
        sp.relation = relation
        sp.gender = gender
        regendered.append(sp)
        older = relation.get("age_group") == "older"
        for (src, dst), cell in list(current_cells.items()):
            if dst != sp.label:
                continue
            term = swap_gender_term(cell.term, gender, older=older)
            suggested = swap_gender_term(cell.suggested_term, gender, older=older)
            current_cells[(src, dst)] = cell.model_copy(
                update={
                    "term": term,
                    "suggested_term": suggested,
                    "edited": cell.edited and term != suggested,
                }
            )
        own = self_terms.get(sp.label, DEFAULT_SELF_TERM)
        self_terms[sp.label] = swap_gender_term(own, gender, older=True) or own
        if sp.label in suggested_self:
            suggested_self[sp.label] = swap_gender_term(suggested_self[sp.label], gender, older=True) or ""
        story = dict(job.story or {})
        characters = dict(story.get("characters") or {})
        if isinstance(characters.get(sp.label), dict):
            characters[sp.label] = {**characters[sp.label], "gender": gender}
            story["characters"] = characters
            job.story = story

    for update in body.cells:
        key = (to_label(update.from_), to_label(update.to))
        cell = current_cells[key]
        if update.term is None:
            new_term, edited = cell.suggested_term, False
        else:
            new_term = update.term
            edited = cell.suggested_term is None or new_term != cell.suggested_term
        if new_term != cell.term or edited != cell.edited:
            current_cells[key] = cell.model_copy(update={"term": new_term, "edited": edited})

    for key, term in body.self_terms.items():
        self_terms[str(parse_speaker_id(key))] = term

    changed_pairs = {
        (str(src), str(dst))
        for (src, dst), cell in current_cells.items()
        if cell.term != before_terms[(src, dst)]
    }
    changed_speakers = {
        label
        for label, term in self_terms.items()
        if term != before_self.get(label, DEFAULT_SELF_TERM)
    }

    matrix.cells = [
        stored_cell(
            str(src),
            str(dst),
            term=cell.term,
            suggested_term=cell.suggested_term,
            edited=cell.edited,
            line_count=cell.line_count,
        )
        for (src, dst), cell in current_cells.items()
    ]
    matrix.self_terms = self_terms
    matrix.suggested_self_terms = suggested_self
    matrix.version = int(matrix.version or 1) + 1

    stale_ids: list[str] = []
    affected_count = 0
    if translate_done(job) and (changed_pairs or changed_speakers):
        affected = [seg for seg in segments_of_pairs(db, job.id, changed_pairs, changed_speakers) if seg.vi]
        affected_count = len(affected)
        stale_ids = [segment_id(seg.idx) for seg in affected]
        newly_stale = mark_translation_stale(affected)
        db.flush()
        for out in segments_out(db, job, newly_stale):
            events.segment_updated(
                job.id,
                segment_id=out.id,
                fields=["translation.stale"],
                segment=segment_event_payload(out),
                after_commit=db,
            )
    bump_data_version(job)
    db.flush()
    for sp in regendered:
        events.speaker_updated(
            job.id,
            speaker_id=api_speaker_id(sp.label),
            fields=["relation"],
            affected_segments=0,
            speaker=speaker_payload(job.id, sp),
            after_commit=db,
        )

    current = matrix_out(db, job, matrix)
    changed_api_pairs = {(src.lower(), dst.lower()) for src, dst in changed_pairs}
    events.address_matrix_updated(
        job.id,
        reason="edited",
        version=current.version,
        status=current.status,
        approved_version=current.approved_version,
        changed_cells=[
            cell.model_dump(mode="json", by_alias=True)
            for cell in current.cells
            if (cell.from_, cell.to) in changed_api_pairs
        ],
        stale_segments=stale_ids,
        matrix=current.model_dump(mode="json", by_alias=True),
        after_commit=db,
    )
    response = AddressMatrixSaved(
        job_id=job.id,
        version=current.version,
        status=current.status,
        approved_version=current.approved_version,
        self_terms=current.self_terms,
        suggested_self_terms=current.suggested_self_terms,
        speakers=current.speakers,
        cells=current.cells,
        stale_segments=affected_count,
    )
    db.commit()
    return response


@router.post(
    "/jobs/{job_id}/address-matrix/approve",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=AddressApproveResponse,
    summary="Duyệt ma trận xưng hô: job chờ nhân vật chuyển sang dịch; job đã dịch thì dịch lại câu stale",
    responses={
        202: {
            "description": (
                "Job awaiting_speakers: AddressApproveQueued (job về queued, next_stage translate). "
                "Job awaiting_review hoặc completed: AddressApproveRetranslate "
                "(task retranslate cho câu stale)."
            )
        },
        **error_responses(400, 401, 404, 409, 422, 429, 503),
    },
)
def approve_address_matrix(
    job: OwnedJob, user: CurrentUser, db: DbSession, body: AddressApproveRequest
) -> AddressApproveQueued | AddressApproveRetranslate:
    """409 VERSION_CONFLICT, TASK_ALREADY_PENDING (address_suggest chưa xong), JOB_BUSY (queued, running),
    JOB_ARCHIVED; 422 INVALID_OPTIONS (job failed hoặc cancelled, details.field "status"); 429 QUEUE_FULL (chỉ
    khi job còn awaiting_speakers); 503 GPU_UNAVAILABLE (chỉ khi phải dịch lại câu stale). Xem
    orchestrator.approve_address_matrix (khoá jobs rồi job_address_matrix, không commit)."""
    result = orchestrator.approve_address_matrix(db, job, actor=user, version=body.version)
    db.commit()
    if isinstance(result, AddressApproveQueued):
        # Job vừa chuyển awaiting_speakers -> queued: giao khâu translate cho worker như POST /jobs, rerun.
        # Lỗi chỉ ghi log vì ma trận đã duyệt và job đã queued; lần advance_job sau sẽ giao lại.
        try:
            orchestrator.advance_job(db, job.id)
            db.commit()
        except Exception:
            db.rollback()
            logger.exception("advance_job lỗi sau khi duyệt ma trận xưng hô của job %s", job.id)
    return result
