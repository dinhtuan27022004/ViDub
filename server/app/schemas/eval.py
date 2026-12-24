"""Schema của router eval: khảo sát MOS (Hợp đồng API, Eval MOS).

- Quản trị: `MosSetList` (GET /eval/mos/sets), `MosResults` (GET /eval/mos/results; format=csv trả bảng
  `MOS_RESULTS_CSV_COLUMNS`).
- Công khai: `MosSessionCreateRequest` -> `MosSessionCreated` (201), `MosSession` (GET phiên),
  `MosRatingsRequest` -> `MosRatingsResponse`. Response không lộ tên hệ thống (chấm mù).
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.common import ApiModel, ItemList, RequestModel, UtcDateTime

MosCriterionKey = Literal["naturalness", "similarity", "sync"]
MosSetStatusName = Literal["open", "closed"]
MosAudioKind = Literal["sample", "reference", "video"]
MosResultsFormat = Literal["json", "csv"]

RATER_NAME_MAX_CHARS = 40
RATING_COMMENT_MAX_CHARS = 500
MOS_SCORE_MIN = 1
MOS_SCORE_MAX = 5
MOS_RESULTS_CSV_COLUMNS: tuple[str, ...] = (
    "system",
    "n",
    "naturalness_mean",
    "naturalness_ci95",
    "similarity_mean",
    "similarity_ci95",
    "sync_mean",
    "sync_ci95",
)


# ---- Bộ khảo sát (công khai) ----
class MosSetPublicStatus(ApiModel):
    """GET /eval/mos/sets/{set_id}/status: trang khảo sát kiểm tra link ngay khi mở; không lộ tên bộ."""

    set_id: str = Field(examples=["set_4m8q2x7c"])
    status: MosSetStatusName


# ---- Bộ khảo sát (quản trị) ----
class MosSetOut(ApiModel):
    id: str = Field(examples=["set_4m8q2x7c"])
    name: str = Field(examples=["Bộ chính v1"])
    status: MosSetStatusName
    main: bool = Field(description="Bộ chính dùng cho báo cáo")
    systems: list[str] = Field(
        description="Khoá hệ thống <adapter>_m<mức>", examples=[["human_ref", "indextts2_vi_m2"]]
    )
    sentences: int = Field(ge=0, examples=[30])
    items: int = Field(ge=0, description="Số bài nghe của bộ", examples=[180])
    items_per_session: int = Field(ge=0, examples=[30])
    raters: int = Field(ge=0, description="Số phiên chấm (mỗi phiên một người nghe)", examples=[14])
    ratings: int = Field(ge=0, description="Số bài đã chấm", examples=[420])
    min_raters: int | None = Field(examples=[20])
    target_raters: int | None = Field(examples=[24])
    link: str = Field(description="Đường dẫn trang chấm công khai", examples=["/eval/set_4m8q2x7c"])
    created_at: UtcDateTime
    closed_at: UtcDateTime | None


MosSetList = ItemList[MosSetOut]


# ---- Phiên chấm (công khai) ----
class MosCriterion(BaseModel):
    """Tiêu chí chấm; only_with_video chỉ xuất hiện ở sync (true)."""

    key: MosCriterionKey
    label: str = Field(examples=["Giọng nghe có tự nhiên không?"])
    min: int = Field(default=MOS_SCORE_MIN, examples=[1])
    max: int = Field(default=MOS_SCORE_MAX, examples=[5])
    # Bỏ khỏi JSON khi null (exclude_if cần pydantic >= 2.12).
    only_with_video: bool | None = Field(
        default=None, description="true: chỉ hỏi ở bài có video", exclude_if=lambda value: value is None
    )


# Tiêu chí mặc định của bộ khảo sát (mos_sets.criteria do build_mos_set ghi).
DEFAULT_MOS_CRITERIA: tuple[MosCriterion, ...] = (
    MosCriterion(key="naturalness", label="Giọng nghe có tự nhiên không?"),
    MosCriterion(key="similarity", label="Giọng có giống giọng gốc của nhân vật không?"),
    MosCriterion(key="sync", label="Lời nói có khớp với khẩu hình và thời gian không?", only_with_video=True),
)


class MosSessionCreateRequest(RequestModel):
    set_id: str = Field(min_length=1, examples=["set_4m8q2x7c"])
    rater_name: str | None = Field(
        default=None,
        description=f"Biệt danh, không bắt buộc, tối đa {RATER_NAME_MAX_CHARS} ký tự",
        examples=["Hội đồng 1"],
    )

    @field_validator("rater_name")
    @classmethod
    def _rater_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        name = value.strip()
        if not name:
            return None
        if len(name) > RATER_NAME_MAX_CHARS:
            raise ValueError(f"Biệt danh dài tối đa {RATER_NAME_MAX_CHARS} ký tự")
        return name


class MosSessionItem(BaseModel):
    """Một bài nghe trong phiên; URL luôn kèm ?session= để giới hạn trong phạm vi phiên."""

    item_id: str = Field(examples=["mi_q7w2k9ze"])
    audio_url: str = Field(examples=["/api/v1/eval/mos/items/mi_q7w2k9ze/audio?session=mos_5q8w2e3r"])
    reference_url: str = Field(
        examples=["/api/v1/eval/mos/items/mi_q7w2k9ze/audio?session=mos_5q8w2e3r&kind=reference"]
    )
    video_url: str | None = Field(
        description="null khi bài không kèm video: không hỏi sync, sync gửi null",
        examples=["/api/v1/eval/mos/items/mi_q7w2k9ze/audio?session=mos_5q8w2e3r&kind=video"],
    )
    text_vi: str = Field(examples=["Sao giờ anh mới tới?"])


class MosSessionCreated(BaseModel):
    """201 Created của POST /eval/mos/sessions (header Location: /api/v1/eval/mos/sessions/{session_id})."""

    session_id: str = Field(examples=["mos_5q8w2e3r"])
    response_code: str = Field(description="Mã lượt trả lời hiện ở cuối khảo sát", examples=["5Q8W-2E3R"])
    set_id: str = Field(examples=["set_4m8q2x7c"])
    criteria: list[MosCriterion]
    items: list[MosSessionItem] = Field(description="Các bài nghe theo thứ tự đã xáo riêng của phiên")
    total: int = Field(ge=0, examples=[30])
    rated_item_ids: list[str] = Field(description="Bài đã chấm (không trả điểm)", examples=[[]])


class MosSession(BaseModel):
    """GET /eval/mos/sessions/{session_id}: mở lại phiên, kể cả khi bộ đã đóng."""

    session_id: str = Field(examples=["mos_5q8w2e3r"])
    response_code: str = Field(examples=["5Q8W-2E3R"])
    set_id: str = Field(examples=["set_4m8q2x7c"])
    rater_name: str | None = Field(examples=["Hội đồng 1"])
    criteria: list[MosCriterion]
    items: list[MosSessionItem]
    total: int = Field(ge=0, examples=[30])
    rated_item_ids: list[str] = Field(examples=[["mi_q7w2k9ze"]])


class MosRatingIn(RequestModel):
    """Điểm một bài: naturalness bắt buộc; similarity tuỳ chọn; sync null ở bài không có video và bắt buộc ở
    bài có video (kiểm ở endpoint vì cần biết bài); comment tối đa 500 ký tự."""

    item_id: str = Field(min_length=1, examples=["mi_q7w2k9ze"])
    naturalness: int = Field(ge=MOS_SCORE_MIN, le=MOS_SCORE_MAX, examples=[4])
    similarity: int | None = Field(default=None, ge=MOS_SCORE_MIN, le=MOS_SCORE_MAX, examples=[3])
    sync: int | None = Field(default=None, ge=MOS_SCORE_MIN, le=MOS_SCORE_MAX, examples=[4])
    comment: str | None = Field(default=None, examples=["Cuối câu hơi nhanh"])

    @field_validator("comment")
    @classmethod
    def _comment(cls, value: str | None) -> str | None:
        if value is None:
            return None
        text = value.strip()
        if not text:
            return None
        if len(text) > RATING_COMMENT_MAX_CHARS:
            raise ValueError(f"Nhận xét dài tối đa {RATING_COMMENT_MAX_CHARS} ký tự")
        return text


class MosRatingsRequest(RequestModel):
    ratings: list[MosRatingIn] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_items(self) -> MosRatingsRequest:
        seen: set[str] = set()
        for rating in self.ratings:
            if rating.item_id in seen:
                raise ValueError(f"Bài {rating.item_id} xuất hiện hai lần trong một lần nộp")
            seen.add(rating.item_id)
        return self


class MosRatingsResponse(BaseModel):
    session_id: str = Field(examples=["mos_5q8w2e3r"])
    saved: int = Field(ge=0, description="Số điểm vừa ghi (ghi đè theo session_id, item_id)", examples=[2])
    rated: int = Field(ge=0, description="Tổng số bài đã chấm của phiên", examples=[2])
    remaining: int = Field(ge=0, examples=[28])


# ---- Kết quả (quản trị) ----
class MosScore(BaseModel):
    mean: float = Field(examples=[3.61])
    ci95: float = Field(description="1.96 × độ lệch chuẩn / căn bậc hai của n", examples=[0.19])


class MosSystemResult(BaseModel):
    system: str = Field(examples=["indextts2_vi_m2"])
    n: int = Field(ge=0, description="Số phiếu của hệ thống", examples=[70])
    naturalness: MosScore | None
    similarity: MosScore | None = Field(description="null với human_ref (“Không tính”)")
    sync: MosScore | None = Field(description="null với hệ thống không kèm video (“Không đo”)")


class MosResults(BaseModel):
    set_id: str = Field(examples=["set_4m8q2x7c"])
    status: MosSetStatusName
    raters: int = Field(ge=0, examples=[14])
    ratings: int = Field(ge=0, examples=[420])
    min_raters: int | None = Field(examples=[20])
    enough_raters: bool = Field(description="false khi raters nhỏ hơn min_raters (chỉ để tham khảo)")
    systems: list[MosSystemResult]
