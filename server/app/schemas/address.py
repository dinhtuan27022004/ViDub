"""Schema của router address: ma trận xưng hô (Hợp đồng API, mục Ma trận xưng hô).

- Ô (cell) có from (người nói), to (người nghe: speaker_id hoặc "all" cho cột “Cả nhóm”), term (từ gọi đang
  dùng), suggested_term (gợi ý của address_suggest), edited, line_count. Đường chéo là self_terms (tự xưng).
- Trường JSON tên "from" là từ khoá Python nên thuộc tính là `from_` với alias "from"; response luôn xuất bằng
  alias.
- status "suggesting" khi address_suggest chưa xong (cells rỗng), "ready" khi đã có gợi ý.
- Ma trận có version riêng: PUT và approve gửi version đã đọc, lệch thì 409 VERSION_CONFLICT với
  details.current là ma trận hiện tại (dạng AddressMatrix).
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from app.core.enums import JobStatus, TaskStatus
from app.schemas.common import ApiModel, RequestModel
from app.schemas.speakers import AddressMatrixBrief, SpeakerApiId, SpeakerRelation

__all__ = [
    "AddressApproveQueued",
    "AddressApproveRequest",
    "AddressApproveResponse",
    "AddressApproveRetranslate",
    "AddressCell",
    "AddressCellUpdate",
    "AddressMatrix",
    "AddressMatrixBrief",
    "AddressMatrixSaved",
    "AddressMatrixUpdate",
    "AddressSpeaker",
    "RetranslateBatch",
]

AddressTerm = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=20),
    Field(description="Từ gọi hoặc tự xưng, 1 đến 20 ký tự", examples=["anh"]),
]
AddresseeId = Annotated[
    str, Field(description='speaker_id của người nghe hoặc "all" (Cả nhóm)', examples=["spk_1"])
]


class AddressSpeaker(ApiModel):
    """Nhân vật trong ma trận: hàng là người nói, cột là người nghe."""

    id: SpeakerApiId
    name: str = Field(examples=["Lão Trương"])
    relation: SpeakerRelation | None


class AddressCell(ApiModel):
    """Người ở hàng (from) gọi người ở cột (to) như thế nào."""

    from_: SpeakerApiId = Field(alias="from")
    to: AddresseeId
    term: str | None = Field(
        description="Từ gọi đang dùng (bản sửa tay hoặc gợi ý); null khi chưa có gợi ý cho cặp",
        examples=["anh"],
    )
    suggested_term: str | None = Field(description="Từ gọi do address_suggest gợi ý", examples=["anh"])
    edited: bool = Field(description="true khi người dùng đã sửa (nút “Về gợi ý”)")
    line_count: int = Field(ge=0, description="Số câu của cặp; 0 thì ô hiện “—”", examples=[31])


class AddressMatrix(ApiModel):
    """GET /jobs/{job_id}/address-matrix (và details.current của 409 VERSION_CONFLICT)."""

    job_id: str = Field(examples=["job_7k2m9qxa"])
    version: int = Field(ge=1, examples=[3])
    status: Literal["suggesting", "ready"]
    approved_version: int | None = Field(description="Version đã duyệt gần nhất, null khi chưa duyệt")
    speakers: list[AddressSpeaker]
    self_terms: dict[str, str] = Field(
        description="Tự xưng theo speaker_id (đường chéo, mặc định “tôi”)", examples=[{"spk_0": "tôi"}]
    )
    suggested_self_terms: dict[str, str] = Field(description="Tự xưng do address_suggest gợi ý")
    cells: list[AddressCell] = Field(
        description='Mọi cặp (from, to) với to gồm cả "all"; rỗng khi suggesting'
    )


# ---- PUT /jobs/{job_id}/address-matrix ----
class AddressCellUpdate(RequestModel):
    """term null nghĩa là “Về gợi ý” (term = suggested_term, edited=false)."""

    from_: SpeakerApiId = Field(alias="from")
    to: AddresseeId
    term: AddressTerm | None

    @model_validator(mode="after")
    def _not_self(self) -> AddressCellUpdate:
        if self.from_ == self.to:
            raise ValueError("from và to phải khác nhau (tự xưng gửi ở self_terms)")
        return self


class AddressMatrixUpdate(RequestModel):
    """Ô và nhân vật không gửi thì giữ nguyên. from/to không thuộc nhân vật của job: 400 VALIDATION_ERROR
    (kiểm ở tầng xử lý vì cần danh sách nhân vật)."""

    version: int = Field(ge=1, description="Version đã đọc", examples=[3])
    self_terms: dict[SpeakerApiId, AddressTerm] = Field(default_factory=dict, examples=[{"spk_1": "em"}])
    cells: list[AddressCellUpdate] = Field(default_factory=list, max_length=400)
    genders: dict[SpeakerApiId, Literal["male", "female"] | None] = Field(
        default_factory=dict,
        description=(
            "Giới tính người dùng sửa (null là chưa rõ), docs/adr/1036: ghi relation.gender của nhân vật, "
            "đổi từ người khác gọi nhân vật đó và từ tự xưng của nhân vật đó theo giới tính mới "
            "(anh ↔ chị, ông ↔ bà…) trước khi áp các ô và self_terms gửi cùng"
        ),
        examples=[{"spk_0": "male"}],
    )

    @model_validator(mode="after")
    def _unique_cells(self) -> AddressMatrixUpdate:
        keys = [(cell.from_, cell.to) for cell in self.cells]
        if len(set(keys)) != len(keys):
            raise ValueError("cells có cặp (from, to) trùng")
        return self


class AddressMatrixSaved(ApiModel):
    """Response của PUT: ma trận sau khi lưu (cells, speakers đủ như GET) kèm số câu bị translation.stale."""

    job_id: str
    version: int = Field(ge=1, examples=[4])
    status: Literal["suggesting", "ready"]
    approved_version: int | None
    self_terms: dict[str, str]
    suggested_self_terms: dict[str, str] = Field(description="Tự xưng gợi ý (đổi theo khi sửa giới tính)")
    speakers: list[AddressSpeaker] = Field(description="Nhân vật kèm relation (giới tính vừa sửa)")
    cells: list[AddressCell]
    stale_segments: int = Field(
        ge=0, description="Số câu bị đánh dấu translation.stale; luôn 0 khi job còn awaiting_speakers"
    )


# ---- POST /jobs/{job_id}/address-matrix/approve ----
class AddressApproveRequest(RequestModel):
    version: int = Field(ge=1, description="Version đã đọc", examples=[4])


class AddressApproveQueued(ApiModel):
    """Job awaiting_speakers: job về queued, khâu kế là translate."""

    job_id: str = Field(examples=["job_7k2m9qxa"])
    status: Literal[JobStatus.QUEUED] = JobStatus.QUEUED
    next_stage: Literal["translate"] = "translate"
    approved_version: int = Field(ge=1, examples=[4])
    queue_position: int | None = Field(ge=1, examples=[1])


class RetranslateBatch(ApiModel):
    """Một task retranslate cho một lô câu translation.stale chưa sửa tay."""

    task_id: str = Field(examples=["task_8m2q5w7c"])
    action: Literal["retranslate"] = "retranslate"
    segments: int = Field(ge=1, description="Số câu trong lô", examples=[44])
    status: TaskStatus


class AddressApproveRetranslate(ApiModel):
    """Job đã dịch (awaiting_review hoặc completed): trạng thái job giữ nguyên, câu stale được dịch lại."""

    job_id: str = Field(examples=["job_7k2m9qxa"])
    status: Literal[JobStatus.AWAITING_REVIEW, JobStatus.COMPLETED]
    approved_version: int = Field(ge=1, examples=[4])
    tasks: list[RetranslateBatch] = Field(description="Rỗng khi không có câu stale")
    kept_manual_edits: int = Field(
        ge=0,
        description="Số câu vi_edited=true không bị ghi đè, chỉ gắn flags.address_mismatch",
        examples=[2],
    )


AddressApproveResponse = AddressApproveQueued | AddressApproveRetranslate
