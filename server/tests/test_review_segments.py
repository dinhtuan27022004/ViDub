"""Router segments: danh sách, xem, PATCH vi, retranslate, shorten (một câu và theo lô), synthesize, audio."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.db.models import Job, Segment, Task
from app.db.session import session_scope
from tests.review_support import enqueued, gpu_online, seed_review_job, stream_events  # noqa: F401

pytestmark = pytest.mark.usefixtures("redis_client")


@pytest.fixture
def owner(make_user: Callable[..., Any], client: TestClient, login_user: Callable[..., str]) -> Any:
    account = make_user()
    login_user(client, account)
    return account


def _url(job_id: str, suffix: str = "") -> str:
    return f"/api/v1/jobs/{job_id}/segments{suffix}"


def _segment(job_id: str, idx: int) -> Segment:
    with session_scope() as db:
        seg = db.get(Segment, (job_id, idx))
        assert seg is not None
        db.expunge(seg)
        return seg


# ---- GET danh sách ----
def test_list_segments_full_shape(client: TestClient, owner: Any, make_job: Callable[..., str]) -> None:
    job_id = seed_review_job(make_job, owner)
    res = client.get(_url(job_id))
    assert res.status_code == 200
    body = res.json()
    assert body["page"] == 1 and body["page_size"] == 1000 and body["total"] == 6
    first = body["items"][0]
    assert first["id"] == "seg_00001"
    assert first["speaker"] == "spk_0"
    assert first["addressee"] == "spk_1"
    assert first["duration"] == 3.0
    assert first["vi_max_chars"] == 51  # round(3.00 × 17)
    # ngân sách âm tiết (ADR 0993, 0998): profile dev đọc bằng mock 0,22 s/âm tiết; câu gốc 7 âm tiết nói
    # 1,6 giây (4,4/giây, chậm hơn giọng 4,5/giây) trong khe 3 giây: tối đa floor(1,6 / 0,22) = 7, tối thiểu
    # ceil(0,85 × 7) = 6 (min_fill 0,85, ADR 1008).
    assert (first["vi_min_syllables"], first["vi_max_syllables"]) == (6, 7)
    # lời 5 âm tiết dưới tối thiểu 6 nên too_short (ADR 1008)
    assert first["flags"]["too_short"] is True and first["flags"]["too_long"] is False
    assert first["words"] == [{"w": "你怎", "start": 1.0, "end": 2.6}]
    assert first["tts"]["audio_url"] == f"/api/v1/jobs/{job_id}/segments/seg_00001/audio?kind=tts"
    assert first["tts"]["status"] == "done" and first["tts"]["stale"] is False
    assert first["translation"] == {"stale": False, "reviewed": False, "review": None}
    by_id = {item["id"]: item for item in body["items"]}
    assert by_id["seg_00003"]["tts"] is None
    assert by_id["seg_00005"]["addressee"] == "all"
    # câu 5 (20.00-24.50) và câu 6 (24.00-26.00) chồng nhau
    assert by_id["seg_00005"]["flags"]["overlap"] is True
    assert by_id["seg_00006"]["flags"]["overlap"] is True
    assert by_id["seg_00004"]["flags"]["overlap"] is False
    assert by_id["seg_00004"]["flags"]["low_confidence"] is True
    assert [item["start"] for item in body["items"]] == sorted(item["start"] for item in body["items"])


def test_list_segments_awaiting_speakers_has_null_vi(
    client: TestClient, owner: Any, make_job: Callable[..., str]
) -> None:
    job_id = seed_review_job(
        make_job, owner, status="awaiting_speakers", translated=False, with_tts=False, matrix=None
    )
    res = client.get(_url(job_id))
    assert res.status_code == 200
    items = res.json()["items"]
    assert all(item["vi"] is None and item["addressee"] is None and item["tts"] is None for item in items)


def test_list_segments_empty_before_asr(client: TestClient, owner: Any, make_job: Callable[..., str]) -> None:
    job_id = make_job(owner, status="running")
    res = client.get(_url(job_id))
    assert res.status_code == 200
    assert res.json() == {"items": [], "page": 1, "page_size": 1000, "total": 0}


def test_list_segments_filters(client: TestClient, owner: Any, make_job: Callable[..., str]) -> None:
    job_id = seed_review_job(make_job, owner)
    with session_scope() as db:
        seg = db.get(Segment, (job_id, 2))
        assert seg is not None
        seg.tts_stale = True
        seg3 = db.get(Segment, (job_id, 3))
        assert seg3 is not None
        seg3.vi_stale = True
        seg3.vi = "Vào nhà đi " * 7  # 21 âm tiết, dài hơn vi_max_syllables (18)
        seg1 = db.get(Segment, (job_id, 1))
        assert seg1 is not None
        seg1.words = [{"w": "你怎么现在才来", "start": 1.0, "end": 4.0}]  # nói cả khe: tối thiểu 10 âm tiết
    ids = lambda res: [item["id"] for item in res.json()["items"]]  # noqa: E731
    assert ids(client.get(_url(job_id), params={"speaker": "spk_1"})) == [
        "seg_00002",
        "seg_00004",
        "seg_00006",
    ]
    assert ids(client.get(_url(job_id), params={"speaker": "spk_9"})) == []
    assert ids(client.get(_url(job_id), params={"speaker": "bogus"})) == []
    assert ids(client.get(_url(job_id), params={"flag": "too_long"})) == ["seg_00003"]
    assert ids(client.get(_url(job_id), params={"flag": "low_confidence"})) == ["seg_00004"]
    # too_short: câu 1 nói cả khe 3 giây (11–13 âm tiết) mà lời chỉ 5 âm tiết; với min_fill 0,85 (ADR 1008)
    # câu 4 và 5 cũng dưới tối thiểu
    too_short = ["seg_00001", "seg_00004", "seg_00005"]
    assert ids(client.get(_url(job_id), params={"flag": "too_short"})) == too_short
    assert ids(client.get(_url(job_id), params={"stale": "true"})) == ["seg_00002", "seg_00003"]
    assert len(ids(client.get(_url(job_id), params={"stale": "false"}))) == 4
    page = client.get(_url(job_id), params={"page": 2, "page_size": 4}).json()
    assert page["total"] == 6 and [item["id"] for item in page["items"]] == ["seg_00005", "seg_00006"]


@pytest.mark.parametrize("params", [{"flag": "loud"}, {"stale": "maybe"}, {"page_size": 1001}, {"page": 0}])
def test_list_segments_bad_query(
    client: TestClient, owner: Any, make_job: Callable[..., str], params: dict[str, Any]
) -> None:
    job_id = seed_review_job(make_job, owner)
    res = client.get(_url(job_id), params=params)
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "VALIDATION_ERROR"


def test_segments_require_login_and_ownership(
    client: TestClient,
    make_user: Callable[..., Any],
    login_user: Callable[..., str],
    make_job: Callable[..., str],
) -> None:
    other = make_user()
    job_id = seed_review_job(make_job, other)
    assert client.get(_url(job_id)).status_code == 401
    me = make_user()
    login_user(client, me)
    for method, suffix in [
        ("get", ""),
        ("get", "/seg_00001"),
        ("patch", "/seg_00001"),
        ("post", "/seg_00001/retranslate"),
        ("post", "/seg_00001/shorten"),
        ("post", "/shorten"),
        ("post", "/seg_00001/synthesize"),
        ("get", "/seg_00001/audio"),
    ]:
        kwargs: dict[str, Any] = {}
        if method == "patch":
            kwargs["json"] = {"vi": "x", "version": 1}
        if suffix == "/shorten":
            kwargs["json"] = {"segment_ids": ["seg_00001"]}
        res = getattr(client, method)(_url(job_id, suffix), **kwargs)
        assert res.status_code == 404, (method, suffix)
        assert res.json()["error"]["code"] == "JOB_NOT_FOUND"


# ---- GET một câu ----
def test_get_segment(client: TestClient, owner: Any, make_job: Callable[..., str]) -> None:
    job_id = seed_review_job(make_job, owner)
    res = client.get(_url(job_id, "/seg_00006"))
    assert res.status_code == 200
    assert res.json()["flags"]["overlap"] is True
    for bad in ("seg_00099", "seg_1", "abc"):
        res = client.get(_url(job_id, f"/{bad}"))
        assert res.status_code == 404
        assert res.json()["error"]["code"] == "SEGMENT_NOT_FOUND"


# ---- PATCH ----
def test_patch_segment_saves_and_marks_stale(
    client: TestClient, owner: Any, make_job: Callable[..., str], redis_client: Any
) -> None:
    job_id = seed_review_job(make_job, owner, status="completed")
    res = client.patch(_url(job_id, "/seg_00001"), json={"vi": "Sao giờ này anh mới tới?", "version": 1})
    assert res.status_code == 200
    body = res.json()
    assert body["vi"] == "Sao giờ này anh mới tới?"
    assert body["vi_edited"] is True
    assert body["version"] == 2
    assert body["tts"]["stale"] is True
    assert body["translation"]["stale"] is False
    with session_scope() as db:
        job = db.get(Job, job_id)
        assert job is not None and job.outputs_stale is True and job.data_version == 1
    events = stream_events(redis_client, job_id, "segment.updated")
    assert len(events) == 1
    assert events[0]["segment_id"] == "seg_00001"
    assert events[0]["segment"]["version"] == 2
    assert set(events[0]["fields"]) >= {"vi", "vi_edited", "tts"}


def test_patch_segment_flags_follow_syllable_count(
    client: TestClient, owner: Any, make_job: Callable[..., str], redis_client: Any
) -> None:
    """PATCH vi: too_long/too_short tính theo số âm tiết của lời vừa sửa (số đọc thành chữ, dấu câu không
    tính) so với ngân sách 10–13 âm tiết của câu 3,00 giây nói kín khe (ADR 0993)."""
    job_id = seed_review_job(make_job, owner)
    with session_scope() as db:
        seg = db.get(Segment, (job_id, 1))
        assert seg is not None
        seg.words = [{"w": "你怎么现在才来", "start": 1.0, "end": 4.0}]
    cases = [
        ("Sao giờ anh mới tới?", False, True),  # 5 âm tiết
        ("Sao giờ này anh mới chịu tới đây vậy hả?", False, True),  # 10 < 11 (min_fill 0,85, ADR 1008)
        ("Anh đến lúc 19 giờ 45, trễ cả tiếng!", False, False),  # 19 = 2, 45 = 3: 12
        ("Có 2024 người đang chờ anh.", False, False),  # 2024 = 7 âm tiết: 12
        ("Có 2024 người đang chờ anh ở ngoài.", True, False),  # 14 > 13
    ]
    for version, (vi, too_long, too_short) in enumerate(cases, start=1):
        res = client.patch(_url(job_id, "/seg_00001"), json={"vi": vi, "version": version})
        assert res.status_code == 200, res.text
        body = res.json()
        assert (body["vi_min_syllables"], body["vi_max_syllables"]) == (11, 13)
        assert (body["flags"]["too_long"], body["flags"]["too_short"]) == (too_long, too_short), vi
    events = stream_events(redis_client, job_id, "segment.updated")
    assert events[-1]["segment"]["flags"]["too_long"] is True
    assert events[-1]["segment"]["vi_max_syllables"] == 13


def test_segment_budget_uses_stored_columns_and_job_tts_pace(
    client: TestClient, owner: Any, make_job: Callable[..., str]
) -> None:
    job_id = seed_review_job(make_job, owner)
    with session_scope() as db:
        seg = db.get(Segment, (job_id, 1))
        assert seg is not None
        seg.vi_max_syllables, seg.vi_min_syllables = 6, 4  # khâu translate đã ghi
        job = db.get(Job, job_id)
        assert job is not None
        job.options = {
            **job.options,
            "tts": {**job.options["tts"], "adapter": "indextts2_vi"},
            "translation": {**job.options["translation"], "min_fill": 0.5},
        }
    items = {item["id"]: item for item in client.get(_url(job_id)).json()["items"]}
    assert (items["seg_00001"]["vi_min_syllables"], items["seg_00001"]["vi_max_syllables"]) == (4, 6)
    assert items["seg_00001"]["flags"]["too_short"] is False  # 5 âm tiết trong 4–6
    # câu 2 chưa có cột: giọng indextts2_vi (0,27 s/âm tiết = 3,7/giây), câu gốc 8 âm tiết nói 1,8 giây
    # (4,4/giây, nhanh hơn giọng 1,2 lần): tối đa floor(1,8 / 0,27 × 1,2) = 8; tối thiểu
    # ceil(0,5 × floor(1,8 / 0,27)) = 3
    assert (items["seg_00002"]["vi_min_syllables"], items["seg_00002"]["vi_max_syllables"]) == (3, 8)


def test_patch_segment_without_tts_keeps_tts_null(
    client: TestClient, owner: Any, make_job: Callable[..., str]
) -> None:
    job_id = seed_review_job(make_job, owner)
    with session_scope() as db:
        seg = db.get(Segment, (job_id, 3))
        assert seg is not None
        seg.vi_stale = True
    res = client.patch(_url(job_id, "/seg_00003"), json={"vi": "Vào nhà đi.", "version": 1})
    assert res.status_code == 200
    assert res.json()["tts"] is None
    assert res.json()["translation"]["stale"] is False
    with session_scope() as db:
        job = db.get(Job, job_id)
        assert job is not None and job.outputs_stale is False  # awaiting_review


def test_patch_segment_version_conflict(client: TestClient, owner: Any, make_job: Callable[..., str]) -> None:
    job_id = seed_review_job(make_job, owner)
    res = client.patch(_url(job_id, "/seg_00001"), json={"vi": "A", "version": 7})
    assert res.status_code == 409
    error = res.json()["error"]
    assert error["code"] == "VERSION_CONFLICT"
    assert error["details"]["current"]["id"] == "seg_00001"
    assert error["details"]["current"]["vi"] == "Sao giờ anh mới tới?"
    assert _segment(job_id, 1).version == 1


@pytest.mark.parametrize(
    "body",
    [{"vi": "A"}, {"vi": "A", "version": 1, "start": 2.0}, {"vi": "A", "version": 0}, {"version": 1}],
)
def test_patch_segment_validation(
    client: TestClient, owner: Any, make_job: Callable[..., str], body: dict[str, Any]
) -> None:
    job_id = seed_review_job(make_job, owner)
    res = client.patch(_url(job_id, "/seg_00001"), json=body)
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "VALIDATION_ERROR"


@pytest.mark.parametrize(
    ("status", "kwargs", "code", "reason"),
    [
        ("queued", {}, "JOB_NOT_REVIEWABLE", None),
        ("running", {}, "JOB_NOT_REVIEWABLE", None),
        ("awaiting_speakers", {"translated": False}, "JOB_NOT_REVIEWABLE", "translate_pending"),
        ("failed", {"translated": False}, "JOB_NOT_REVIEWABLE", "translate_pending"),
        ("completed", {"archived": True}, "JOB_ARCHIVED", None),
    ],
)
def test_patch_segment_state_checks(
    client: TestClient,
    owner: Any,
    make_job: Callable[..., str],
    status: str,
    kwargs: dict[str, Any],
    code: str,
    reason: str | None,
) -> None:
    job_id = seed_review_job(make_job, owner, status=status, **kwargs)
    res = client.patch(_url(job_id, "/seg_00001"), json={"vi": "A", "version": 1})
    assert res.status_code == 409
    error = res.json()["error"]
    assert error["code"] == code
    if reason:
        assert error["details"]["reason"] == reason


def test_patch_missing_segment(client: TestClient, owner: Any, make_job: Callable[..., str]) -> None:
    job_id = seed_review_job(make_job, owner)
    res = client.patch(_url(job_id, "/seg_00042"), json={"vi": "A", "version": 1})
    assert res.status_code == 404
    assert res.json()["error"]["code"] == "SEGMENT_NOT_FOUND"


# ---- retranslate ----
@pytest.mark.usefixtures("gpu_online")
def test_retranslate_creates_task(
    client: TestClient,
    owner: Any,
    make_job: Callable[..., str],
    enqueued: list[tuple[str | None, list[str]]],  # noqa: F811
    redis_client: Any,
) -> None:
    job_id = seed_review_job(make_job, owner)
    res = client.post(_url(job_id, "/seg_00003/retranslate"))
    assert res.status_code == 202
    body = res.json()
    assert body["action"] == "retranslate" and body["status"] == "queued"
    assert body["job_id"] == job_id and body["segment_id"] == "seg_00003"
    assert body["queue_position"] == 1
    assert body["eta_hint"] == "Đang nạp model, khoảng 30 giây"
    with session_scope() as db:
        task = db.get(Task, body["task_id"])
        assert task is not None
        assert (task.action, task.status, task.segment_idx, task.owner_id) == (
            "retranslate",
            "queued",
            3,
            owner.id,
        )
    assert enqueued == [(job_id, [body["task_id"]])]
    assert redis_client.get(f"task:{body['task_id']}:celery") == "celery-1"
    events = stream_events(redis_client, job_id, "task.updated")
    assert events[0]["task_id"] == body["task_id"] and events[0]["status"] == "queued"
    assert events[0]["segment_id"] == "seg_00003" and events[0]["queue_position"] == 1

    again = client.post(_url(job_id, "/seg_00003/retranslate"))
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "TASK_ALREADY_PENDING"
    assert again.json()["error"]["details"]["task_ids"] == [body["task_id"]]
    # shorten cũng bị chặn khi câu đang dịch lại
    blocked = client.post(_url(job_id, "/seg_00003/shorten"))
    assert blocked.status_code == 409
    # câu khác vẫn nhận, đứng sau trong hàng
    other = client.post(_url(job_id, "/seg_00004/retranslate"))
    assert other.status_code == 202 and other.json()["queue_position"] == 2


def test_retranslate_gpu_offline(
    client: TestClient,
    owner: Any,
    make_job: Callable[..., str],
    enqueued: list[Any],  # noqa: F811
) -> None:
    job_id = seed_review_job(make_job, owner)
    res = client.post(_url(job_id, "/seg_00003/retranslate"))
    assert res.status_code == 503
    assert res.json()["error"]["code"] == "GPU_UNAVAILABLE"
    with session_scope() as db:
        assert db.query(Task).count() == 0
    assert enqueued == []


@pytest.mark.usefixtures("gpu_online", "enqueued")
def test_retranslate_needs_approved_matrix(
    client: TestClient, owner: Any, make_job: Callable[..., str]
) -> None:
    job_id = seed_review_job(make_job, owner, approved=False)
    res = client.post(_url(job_id, "/seg_00003/retranslate"))
    assert res.status_code == 409
    error = res.json()["error"]
    assert error["code"] == "ADDRESS_MATRIX_NOT_APPROVED"
    assert error["details"] == {"version": 3, "approved_version": None}


@pytest.mark.usefixtures("gpu_online", "enqueued")
def test_retranslate_state_checks(client: TestClient, owner: Any, make_job: Callable[..., str]) -> None:
    job_id = seed_review_job(make_job, owner, status="awaiting_speakers", translated=False)
    res = client.post(_url(job_id, "/seg_00001/retranslate"))
    assert res.status_code == 409
    assert res.json()["error"]["details"]["reason"] == "translate_pending"
    missing = client.post(_url(job_id, "/seg_00077/retranslate"))
    assert missing.status_code == 404 and missing.json()["error"]["code"] == "SEGMENT_NOT_FOUND"


# ---- shorten ----
@pytest.mark.usefixtures("gpu_online")
def test_shorten_single(
    client: TestClient,
    owner: Any,
    make_job: Callable[..., str],
    enqueued: list[Any],  # noqa: F811
) -> None:
    job_id = seed_review_job(make_job, owner)
    res = client.post(_url(job_id, "/seg_00001/shorten"))
    assert res.status_code == 202
    body = res.json()
    assert body["action"] == "shorten" and body["segment_id"] == "seg_00001"
    with session_scope() as db:
        task = db.get(Task, body["task_id"])
        assert task is not None
        # ngân sách theo câu: ký tự (tương thích) và âm tiết (ADR 0993, 0998): profile dev 0,22 s/âm tiết,
        # câu gốc nói 1,6 giây nên tối đa 7
        assert task.params == {"max_chars": {"seg_00001": 51}, "max_syllables": {"seg_00001": 7}}
    assert len(enqueued) == 1


@pytest.mark.usefixtures("gpu_online", "enqueued")
def test_shorten_single_needs_vi(client: TestClient, owner: Any, make_job: Callable[..., str]) -> None:
    job_id = seed_review_job(make_job, owner)
    with session_scope() as db:
        seg = db.get(Segment, (job_id, 1))
        assert seg is not None
        seg.vi = None
    res = client.post(_url(job_id, "/seg_00001/shorten"))
    assert res.status_code == 422
    error = res.json()["error"]
    assert error["code"] == "REVIEW_INCOMPLETE"
    assert error["details"] == {"segments_missing_vi": ["seg_00001"]}


@pytest.mark.usefixtures("gpu_online")
def test_shorten_batch(
    client: TestClient,
    owner: Any,
    make_job: Callable[..., str],
    enqueued: list[Any],  # noqa: F811
    redis_client: Any,
) -> None:
    job_id = seed_review_job(make_job, owner)
    res = client.post(_url(job_id, "/shorten"), json={"segment_ids": ["seg_00004", "seg_00002"]})
    assert res.status_code == 202
    body = res.json()
    assert body["action"] == "shorten" and body["segment_ids"] == ["seg_00002", "seg_00004"]
    assert body["queue_position"] == 1
    with session_scope() as db:
        task = db.get(Task, body["task_id"])
        assert task is not None
        assert task.segment_idx is None
        assert task.params["segments"] == [2, 4]
        assert task.params["max_chars"] == {"seg_00002": 51, "seg_00004": 68}
    events = stream_events(redis_client, job_id, "task.updated")
    assert events[-1]["segment_id"] is None

    clash = client.post(_url(job_id, "/shorten"), json={"segment_ids": ["seg_00001", "seg_00004"]})
    assert clash.status_code == 409
    assert clash.json()["error"]["details"] == {"segment_ids": ["seg_00004"]}
    single = client.post(_url(job_id, "/seg_00002/retranslate"))
    assert single.status_code == 409
    assert single.json()["error"]["details"]["task_ids"] == [body["task_id"]]


@pytest.mark.usefixtures("gpu_online", "enqueued")
def test_shorten_batch_errors(client: TestClient, owner: Any, make_job: Callable[..., str]) -> None:
    job_id = seed_review_job(make_job, owner)
    missing = client.post(_url(job_id, "/shorten"), json={"segment_ids": ["seg_00001", "seg_00099"]})
    assert missing.status_code == 404
    assert missing.json()["error"]["details"] == {"segment_ids": ["seg_00099"]}
    for bad in ([], ["seg_00001", "seg_00001"], [f"seg_{n:05d}" for n in range(1, 202)], ["abc"]):
        res = client.post(_url(job_id, "/shorten"), json={"segment_ids": bad})
        assert res.status_code == 400, bad
    with session_scope() as db:
        seg = db.get(Segment, (job_id, 5))
        assert seg is not None
        seg.vi = ""
    no_vi = client.post(_url(job_id, "/shorten"), json={"segment_ids": ["seg_00001", "seg_00005"]})
    assert no_vi.status_code == 422
    assert no_vi.json()["error"]["details"] == {"segments_missing_vi": ["seg_00005"]}


# ---- synthesize ----
@pytest.mark.usefixtures("gpu_online")
def test_synthesize(
    client: TestClient,
    owner: Any,
    make_job: Callable[..., str],
    enqueued: list[Any],  # noqa: F811
) -> None:
    job_id = seed_review_job(make_job, owner)
    res = client.post(_url(job_id, "/seg_00003/synthesize"))
    assert res.status_code == 202
    body = res.json()
    assert body["action"] == "synthesize"
    with session_scope() as db:
        task = db.get(Task, body["task_id"])
        assert task is not None
        assert task.params["duration_mode"] == 2
        # độ dài mục tiêu là cửa sổ nói thật theo mốc từ (0,6 giây), không phải cả khe (ADR 1008)
        assert task.params["target_duration"] == 0.6
        assert isinstance(task.params["seed"], int)
    again = client.post(_url(job_id, "/seg_00003/synthesize"))
    assert again.status_code == 409 and again.json()["error"]["code"] == "TASK_ALREADY_PENDING"
    # retranslate cùng câu không bị synthesize chặn
    assert client.post(_url(job_id, "/seg_00003/retranslate")).status_code == 202


@pytest.mark.usefixtures("gpu_online", "enqueued")
def test_synthesize_review_incomplete(client: TestClient, owner: Any, make_job: Callable[..., str]) -> None:
    job_id = seed_review_job(make_job, owner, with_refs=False)
    with session_scope() as db:
        seg = db.get(Segment, (job_id, 4))
        assert seg is not None
        seg.vi = None
    res = client.post(_url(job_id, "/seg_00004/synthesize"))
    assert res.status_code == 422
    assert res.json()["error"]["details"] == {
        "segments_missing_vi": ["seg_00004"],
        "segments_bad_time": [],
        "speakers_without_voice": ["spk_1"],
    }


# ---- audio ----
def test_segment_audio_tts_range_and_etag(
    client: TestClient, owner: Any, make_job: Callable[..., str]
) -> None:
    job_id = seed_review_job(make_job, owner)
    res = client.get(_url(job_id, "/seg_00001/audio"))
    assert res.status_code == 200
    assert res.headers["content-type"] == "audio/wav"
    assert res.headers["etag"] == '"seg_00001-v1-tts"'
    assert res.headers["accept-ranges"] == "bytes"
    assert res.headers["cache-control"] == "no-cache"
    assert res.content[:4] == b"RIFF"
    size = len(res.content)
    part = client.get(_url(job_id, "/seg_00001/audio"), headers={"Range": "bytes=0-99"})
    assert part.status_code == 206
    assert part.headers["content-range"] == f"bytes 0-99/{size}"
    assert part.content == res.content[:100]
    cached = client.get(_url(job_id, "/seg_00001/audio"), headers={"If-None-Match": '"seg_00001-v1-tts"'})
    assert cached.status_code == 304
    outside = client.get(_url(job_id, "/seg_00001/audio"), headers={"Range": f"bytes={size + 10}-"})
    assert outside.status_code == 416
    none = client.get(_url(job_id, "/seg_00003/audio"))
    assert none.status_code == 404 and none.json()["error"]["code"] == "OUTPUT_NOT_FOUND"


def test_segment_audio_source_and_vocals(
    client: TestClient, owner: Any, make_job: Callable[..., str]
) -> None:
    from tests.review_support import wav_info

    job_id = seed_review_job(make_job, owner)
    for kind in ("source", "vocals"):
        res = client.get(_url(job_id, "/seg_00003/audio"), params={"kind": kind})
        assert res.status_code == 200, res.text
        assert res.headers["etag"] == f'"seg_00003-v1-{kind}"'
        assert res.content[:4] == b"RIFF"
        # 4 giây PCM 16-bit mono 16 kHz
        assert abs(len(res.content) - 44 - 4 * 16000 * 2) < 2000
    assert wav_info is not None
    bad = client.get(_url(job_id, "/seg_00003/audio"), params={"kind": "music"})
    assert bad.status_code == 400


def test_segment_audio_missing_stems(client: TestClient, owner: Any, make_job: Callable[..., str]) -> None:
    job_id = seed_review_job(make_job, owner, with_audio=False)
    res = client.get(_url(job_id, "/seg_00003/audio"), params={"kind": "vocals"})
    assert res.status_code == 404 and res.json()["error"]["code"] == "OUTPUT_NOT_FOUND"
