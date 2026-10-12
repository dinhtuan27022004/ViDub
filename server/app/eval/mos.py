"""Logic MOS dùng chung cho router eval và các script (Hợp đồng API, Eval MOS).

- Chia bài: mỗi phiên nhận items_per_session bài theo hình vuông Latin (mỗi câu một lần, mỗi hệ thống
  items_per_session / số hệ thống bài), thứ tự xáo riêng; hàng của hình vuông xoay vòng theo số phiên đã có.
- Tổng hợp: mean và ci95 = 1.96 × độ lệch chuẩn mẫu / √n theo từng hệ thống và tiêu chí; similarity của
  human_ref là null; sync null khi hệ thống không có bài kèm video.
- Xoá lượt trả lời: theo mã 5Q8W-2E3R (app.ids.session_id_from_response_code), CASCADE mos_ratings.
- Thứ tự hệ thống (bảng kết quả, danh sách bộ): human_ref trước, các hệ thống còn lại theo bảng chữ cái
  (docs/adr/0883-thu-tu-he-thong-va-chia-bai-mos.md).
"""

from __future__ import annotations

import csv
import io
import math
import random
import statistics
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.db.models import MosItem, MosRating, MosSession, MosSet
from app.db.session import get_for_update
from app.ids import response_code
from app.schemas.eval import (
    DEFAULT_MOS_CRITERIA,
    MOS_RESULTS_CSV_COLUMNS,
    MosCriterion,
    MosResults,
    MosScore,
    MosSessionItem,
    MosSystemResult,
)

HUMAN_REF_SYSTEM = "human_ref"
CI95_Z = 1.96
ITEM_AUDIO_URL = "/api/v1/eval/mos/items/{item_id}/audio?session={session_id}"


@dataclass(frozen=True, slots=True)
class DeletedSession:
    session_id: str
    response_code: str
    ratings_deleted: int


# ---- Câu nguồn, hệ thống ----
def sentence_key(item: MosItem) -> str:
    """Câu nguồn của bài: (src_job_id, src_seg_idx) khi có, ngược lại text_vi."""
    if item.src_job_id is not None and item.src_seg_idx is not None:
        return f"seg:{item.src_job_id}:{item.src_seg_idx}"
    return f"text:{item.text_vi.strip()}"


def ordered_systems(systems: Iterable[str]) -> list[str]:
    """human_ref trước, các hệ thống còn lại theo bảng chữ cái."""
    unique = set(systems)
    rest = sorted(unique - {HUMAN_REF_SYSTEM})
    return ([HUMAN_REF_SYSTEM] if HUMAN_REF_SYSTEM in unique else []) + rest


def set_criteria(mos_set: MosSet) -> list[MosCriterion]:
    """Tiêu chí của bộ (mos_sets.criteria); cột rỗng hoặc hỏng thì dùng tiêu chí mặc định."""
    raw = mos_set.criteria or []
    try:
        criteria = [MosCriterion.model_validate(entry) for entry in raw]
    except ValueError:
        criteria = []
    return criteria or [criterion.model_copy() for criterion in DEFAULT_MOS_CRITERIA]


# ---- Chia bài theo hình vuông Latin ----
def assign_items(
    items: Sequence[MosItem], *, session_index: int, items_per_session: int, rng: random.Random
) -> list[str]:
    """Chọn items_per_session bài cho phiên thứ session_index (từ 0) theo hình vuông Latin trên (câu nguồn,
    hệ thống), rồi xáo thứ tự bằng rng. Câu nguồn là (src_job_id, src_seg_idx) hoặc text_vi khi không có.
    Trả danh sách item_id (lưu mos_sessions.item_order).

    Câu thứ j (theo thứ tự cố định) của phiên r nhận hệ thống thứ (j + r) mod S; khi bộ không đủ ô (câu thiếu
    hệ thống đó) thì lấy hệ thống kế tiếp có bài. items_per_session nhỏ hơn số câu thì phiên r lấy khối câu
    liên tiếp bắt đầu từ (r × items_per_session) mod N.
    """
    if not items or items_per_session <= 0:
        return []
    systems = ordered_systems(item.system for item in items)
    grid: dict[str, dict[str, MosItem]] = defaultdict(dict)
    for item in sorted(items, key=lambda it: it.id):
        grid[sentence_key(item)].setdefault(item.system, item)
    sentences = sorted(grid)
    n_sentences = len(sentences)
    n_systems = len(systems)
    count = min(items_per_session, n_sentences)
    start = (session_index * count) % n_sentences
    chosen: list[str] = []
    for offset in range(count):
        position = (start + offset) % n_sentences
        cells = grid[sentences[position]]
        preferred = (position + session_index) % n_systems
        for shift in range(n_systems):
            system = systems[(preferred + shift) % n_systems]
            if system in cells:
                chosen.append(cells[system].id)
                break
    rng.shuffle(chosen)
    return chosen


def session_items(db: Session, session: MosSession) -> list[MosSessionItem]:
    """Bài của phiên theo đúng item_order; URL luôn kèm ?session= (không lộ tên hệ thống)."""
    order = [str(item_id) for item_id in session.item_order or []]
    items = {item.id: item for item in db.scalars(select(MosItem).where(MosItem.id.in_(order))).all()}
    result: list[MosSessionItem] = []
    for item_id in order:
        item = items.get(item_id)
        if item is None:
            continue
        base = ITEM_AUDIO_URL.format(item_id=item.id, session_id=session.id)
        result.append(
            MosSessionItem(
                item_id=item.id,
                audio_url=base,
                reference_url=f"{base}&kind=reference",
                video_url=f"{base}&kind=video" if item.video_path else None,
                text_vi=item.text_vi,
            )
        )
    return result


def rated_item_ids(db: Session, session: MosSession) -> list[str]:
    """Bài đã chấm của phiên, theo thứ tự item_order (không trả điểm)."""
    rated = set(db.scalars(select(MosRating.item_id).where(MosRating.session_id == session.id)).all())
    return [str(item_id) for item_id in session.item_order or [] if item_id in rated]


# ---- Tổng hợp ----
def score(values: Sequence[int]) -> MosScore | None:
    """mean và ci95 = 1.96 × độ lệch chuẩn mẫu / √n (làm tròn 2 chữ số); n < 2 thì ci95 0; rỗng: None."""
    if not values:
        return None
    n = len(values)
    mean = statistics.fmean(values)
    ci95 = CI95_Z * statistics.stdev(values) / math.sqrt(n) if n >= 2 else 0.0
    return MosScore(mean=round(mean, 2), ci95=round(ci95, 2))


def count_raters(db: Session, set_id: str) -> int:
    """Số người chấm của bộ: phiên đã nộp ít nhất một điểm. Phiên mở link rồi bỏ đi không tính, để
    enough_raters và câu “Cần thêm n người” phản ánh đúng số người có điểm
    (docs/adr/0887-dem-nguoi-cham-mos.md)."""
    return int(
        db.scalar(
            select(func.count(func.distinct(MosRating.session_id)))
            .join(MosSession, MosSession.id == MosRating.session_id)
            .where(MosSession.set_id == set_id)
        )
        or 0
    )


def set_systems(db: Session, set_id: str) -> list[str]:
    rows = db.scalars(select(MosItem.system).where(MosItem.set_id == set_id).distinct()).all()
    return ordered_systems(rows)


def aggregate_results(db: Session, mos_set: MosSet) -> MosResults:
    """Tổng hợp điểm của bộ: raters (số phiên đã nộp ít nhất một điểm), ratings (số điểm), enough_raters
    (raters ≥ min_respondents, min_respondents null thì true), systems theo thứ tự human_ref rồi bảng chữ
    cái."""
    raters = count_raters(db, mos_set.id)
    rows = db.execute(
        select(MosItem.system, MosRating.naturalness, MosRating.similarity, MosRating.sync)
        .join(MosItem, MosItem.id == MosRating.item_id)
        .join(MosSession, MosSession.id == MosRating.session_id)
        .where(MosSession.set_id == mos_set.id)
    ).all()
    naturalness: dict[str, list[int]] = defaultdict(list)
    similarity: dict[str, list[int]] = defaultdict(list)
    sync: dict[str, list[int]] = defaultdict(list)
    for system, nat, sim, syn in rows:
        naturalness[system].append(int(nat))
        if sim is not None and system != HUMAN_REF_SYSTEM:
            similarity[system].append(int(sim))
        if syn is not None:
            sync[system].append(int(syn))
    systems = [
        MosSystemResult(
            system=system,
            n=len(naturalness.get(system, [])),
            naturalness=score(naturalness.get(system, [])),
            similarity=None if system == HUMAN_REF_SYSTEM else score(similarity.get(system, [])),
            sync=score(sync.get(system, [])),
        )
        for system in set_systems(db, mos_set.id)
    ]
    min_raters = mos_set.min_respondents
    return MosResults(
        set_id=mos_set.id,
        status=mos_set.status,  # type: ignore[arg-type]
        raters=raters,
        ratings=len(rows),
        min_raters=min_raters,
        enough_raters=True if min_raters is None else raters >= min_raters,
        systems=systems,
    )


def _cell(value: float | None) -> str:
    return "" if value is None else f"{value:.2f}"


def results_csv(results: MosResults) -> str:
    """Bảng CSV một dòng mỗi hệ thống với cột MOS_RESULTS_CSV_COLUMNS, ô null để trống, số làm tròn 2 chữ
    số."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(MOS_RESULTS_CSV_COLUMNS)
    for system in results.systems:
        row: list[Any] = [system.system, system.n]
        for metric in (system.naturalness, system.similarity, system.sync):
            row += [_cell(metric.mean if metric else None), _cell(metric.ci95 if metric else None)]
        writer.writerow(row)
    return buffer.getvalue()


# ---- Xoá lượt trả lời ----
def delete_session(db: Session, session_id: str) -> DeletedSession | None:
    """Xoá mos_sessions (CASCADE mos_ratings) trong transaction của db; None khi không có. Người gọi ghi
    admin_audit_log mos.response_delete (endpoint) và commit."""
    session = get_for_update(db, MosSession, session_id, key_update=True)
    if session is None:
        return None
    ratings = int(
        db.scalar(select(func.count()).select_from(MosRating).where(MosRating.session_id == session_id)) or 0
    )
    code = session.response_code or response_code(session_id)
    db.execute(delete(MosSession).where(MosSession.id == session_id))
    db.expunge(session)
    return DeletedSession(session_id=session_id, response_code=code, ratings_deleted=ratings)


__all__ = [
    "CI95_Z",
    "HUMAN_REF_SYSTEM",
    "DeletedSession",
    "aggregate_results",
    "assign_items",
    "count_raters",
    "delete_session",
    "ordered_systems",
    "rated_item_ids",
    "results_csv",
    "score",
    "sentence_key",
    "session_items",
    "set_criteria",
    "set_systems",
]
