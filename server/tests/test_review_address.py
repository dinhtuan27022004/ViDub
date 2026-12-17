"""Router address: GET, PUT (khoá lạc quan, đánh dấu câu stale), approve (qua orchestrator)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.db.models import Job, JobAddressMatrix, Segment, Speaker, Task
from app.db.session import session_scope
from tests.review_support import enqueued, gpu_online, seed_review_job, stream_events  # noqa: F401

pytestmark = pytest.mark.usefixtures("redis_client")


@pytest.fixture
def owner(make_user: Callable[..., Any], client: TestClient, login_user: Callable[..., str]) -> Any:
    account = make_user()
    login_user(client, account)
    return account


@pytest.fixture
def stage_calls(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str, int]]:
    """Không đẩy khâu vào Celery thật khi orchestrator chuyển job sang queued/running."""
    calls: list[tuple[str, str, int]] = []

    def fake_enqueue(job_id: str, stage: Any, attempt: int) -> str:
        calls.append((job_id, str(stage), attempt))
        return f"celery-stage-{len(calls)}"

    monkeypatch.setattr("app.worker.tasks.enqueue_stage", fake_enqueue)
    return calls


def _url(job_id: str, suffix: str = "") -> str:
    return f"/api/v1/jobs/{job_id}/address-matrix{suffix}"


def _segments(job_id: str) -> dict[int, Segment]:
    with session_scope() as db:
        rows = db.query(Segment).filter(Segment.job_id == job_id).all()
        for row in rows:
            db.expunge(row)
        return {row.idx: row for row in rows}


# ---- GET ----
def test_get_matrix_full_grid(client: TestClient, owner: Any, make_job: Callable[..., str]) -> None:
    job_id = seed_review_job(make_job, owner)
    res = client.get(_url(job_id))
    assert res.status_code == 200
    body = res.json()
    assert body["job_id"] == job_id and body["version"] == 3 and body["status"] == "ready"
    assert body["approved_version"] == 3
    assert body["speakers"] == [
        {
            "id": "spk_0",
            "name": "Lão Trương",
            "relation": {"age_group": "older", "gender": "male", "role": None},
        },
        {"id": "spk_1", "name": "Nhân vật 2", "relation": None},
    ]
    assert body["self_terms"] == {"spk_0": "tôi", "spk_1": "tôi"}
    assert body["suggested_self_terms"] == {"spk_0": "tôi", "spk_1": "tôi"}
    assert body["cells"] == [
        {
            "from": "spk_0",
            "to": "spk_1",
            "term": "anh",
            "suggested_term": "anh",
            "edited": False,
            "line_count": 2,
        },
        {
            "from": "spk_0",
            "to": "all",
            "term": "mọi người",
            "suggested_term": "mọi người",
            "edited": False,
            "line_count": 1,
        },
        {
            "from": "spk_1",
            "to": "spk_0",
            "term": "ông",
            "suggested_term": "ông",
            "edited": False,
            "line_count": 3,
        },
        {
            "from": "spk_1",
            "to": "all",
            "term": None,
            "suggested_term": None,
            "edited": False,
            "line_count": 0,
        },
    ]


def test_get_matrix_suggesting_and_missing(
    client: TestClient, owner: Any, make_job: Callable[..., str]
) -> None:
    suggesting = seed_review_job(
        make_job, owner, status="awaiting_speakers", translated=False, matrix="suggesting"
    )
    body = client.get(_url(suggesting)).json()
    assert body["status"] == "suggesting" and body["cells"] == [] and body["approved_version"] is None
    assert body["self_terms"] == {"spk_0": "tôi", "spk_1": "tôi"}
    assert body["suggested_self_terms"] == {}
    none = seed_review_job(make_job, owner, status="awaiting_speakers", translated=False, matrix=None)
    for res in (client.get(_url(none)), client.put(_url(none), json={"version": 1})):
        assert res.status_code == 404 and res.json()["error"]["code"] == "ADDRESS_MATRIX_NOT_FOUND"


def test_matrix_ownership(
    client: TestClient,
    make_user: Callable[..., Any],
    login_user: Callable[..., str],
    make_job: Callable[..., str],
) -> None:
    other = make_user()
    job_id = seed_review_job(make_job, other)
    assert client.get(_url(job_id)).status_code == 401
    login_user(client, make_user())
    for res in (
        client.get(_url(job_id)),
        client.put(_url(job_id), json={"version": 3}),
        client.post(_url(job_id, "/approve"), json={"version": 3}),
    ):
        assert res.status_code == 404 and res.json()["error"]["code"] == "JOB_NOT_FOUND"


# ---- PUT ----
def test_put_matrix_marks_translated_segments_stale(
    client: TestClient, owner: Any, make_job: Callable[..., str], redis_client: Any
) -> None:
    job_id = seed_review_job(make_job, owner)
    res = client.put(
        _url(job_id),
        json={
            "version": 3,
            "self_terms": {"spk_1": "em"},
            "cells": [{"from": "spk_1", "to": "spk_0", "term": "bác"}],
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["version"] == 4 and body["approved_version"] == 3 and body["status"] == "ready"
    assert body["self_terms"] == {"spk_0": "tôi", "spk_1": "em"}
    cell = next(c for c in body["cells"] if (c["from"], c["to"]) == ("spk_1", "spk_0"))
    assert cell == {
        "from": "spk_1",
        "to": "spk_0",
        "term": "bác",
        "suggested_term": "ông",
        "edited": True,
        "line_count": 3,
    }
    assert len(body["cells"]) == 4
    assert body["stale_segments"] == 3
    segments = _segments(job_id)
    assert [idx for idx, seg in sorted(segments.items()) if seg.vi_stale] == [2, 4, 6]
    assert segments[2].version == 2 and segments[2].vi == "Đường kẹt xe quá, xin lỗi nhé."
    with session_scope() as db:
        job = db.get(Job, job_id)
        matrix = db.get(JobAddressMatrix, job_id)
        assert job is not None and job.data_version == 1
        assert matrix is not None and matrix.self_terms == {"SPK_0": "tôi", "SPK_1": "em"}
        stored = next(c for c in matrix.cells if (c["from"], c["to"]) == ("SPK_1", "SPK_0"))
        assert stored["term"] == "bác" and stored["edited"] is True
    matrix_events = stream_events(redis_client, job_id, "address_matrix.updated")
    assert len(matrix_events) == 1
    event = matrix_events[0]
    assert event["reason"] == "edited" and event["version"] == 4
    assert event["stale_segments"] == ["seg_00002", "seg_00004", "seg_00006"]
    assert [(c["from"], c["to"]) for c in event["changed_cells"]] == [("spk_1", "spk_0")]
    assert event["matrix"]["self_terms"]["spk_1"] == "em"
    assert len(stream_events(redis_client, job_id, "segment.updated")) == 3

    # “Về gợi ý”: term null -> term = suggested_term, edited false
    back = client.put(
        _url(job_id), json={"version": 4, "cells": [{"from": "spk_1", "to": "spk_0", "term": None}]}
    )
    assert back.status_code == 200
    cell = next(c for c in back.json()["cells"] if (c["from"], c["to"]) == ("spk_1", "spk_0"))
    assert cell["term"] == "ông" and cell["edited"] is False
    assert back.json()["version"] == 5 and back.json()["stale_segments"] == 3
    assert len(stream_events(redis_client, job_id, "segment.updated")) == 3  # câu đã stale không phát lại


def test_put_matrix_before_translate_has_no_stale(
    client: TestClient, owner: Any, make_job: Callable[..., str]
) -> None:
    job_id = seed_review_job(
        make_job, owner, status="awaiting_speakers", translated=False, with_tts=False, approved=False
    )
    res = client.put(
        _url(job_id),
        json={
            "version": 3,
            "self_terms": {"spk_0": "ta"},
            "cells": [{"from": "spk_0", "to": "all", "term": "các ngươi"}],
        },
    )
    assert res.status_code == 200
    assert res.json()["stale_segments"] == 0
    assert not any(seg.vi_stale for seg in _segments(job_id).values())
    same = client.put(
        _url(job_id), json={"version": 4, "cells": [{"from": "spk_0", "to": "spk_1", "term": "anh"}]}
    )
    cell = next(c for c in same.json()["cells"] if (c["from"], c["to"]) == ("spk_0", "spk_1"))
    assert cell["edited"] is False  # trùng gợi ý thì không tính là sửa tay


def test_put_matrix_conflicts(client: TestClient, owner: Any, make_job: Callable[..., str]) -> None:
    job_id = seed_review_job(make_job, owner)
    res = client.put(_url(job_id), json={"version": 2, "self_terms": {"spk_0": "ta"}})
    assert res.status_code == 409
    error = res.json()["error"]
    assert error["code"] == "VERSION_CONFLICT"
    assert error["details"]["current"]["version"] == 3
    assert len(error["details"]["current"]["cells"]) == 4

    suggesting = seed_review_job(
        make_job, owner, status="awaiting_speakers", translated=False, matrix="suggesting"
    )
    with session_scope() as db:
        matrix = db.get(JobAddressMatrix, suggesting)
        assert matrix is not None
        matrix.suggest_task_id = "task_3r6t9w2y"
    res = client.put(_url(suggesting), json={"version": 3})
    assert res.status_code == 409
    assert res.json()["error"] == {
        "code": "TASK_ALREADY_PENDING",
        "message": res.json()["error"]["message"],
        "details": {"task_ids": ["task_3r6t9w2y"]},
    }


@pytest.mark.parametrize(
    ("status", "archived", "code"),
    [
        ("queued", False, "JOB_NOT_REVIEWABLE"),
        ("running", False, "JOB_NOT_REVIEWABLE"),
        ("completed", True, "JOB_ARCHIVED"),
    ],
)
def test_put_matrix_states(
    client: TestClient, owner: Any, make_job: Callable[..., str], status: str, archived: bool, code: str
) -> None:
    job_id = seed_review_job(make_job, owner, status=status, archived=archived)
    res = client.put(_url(job_id), json={"version": 3})
    assert res.status_code == 409 and res.json()["error"]["code"] == code


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"version": 3, "cells": [{"from": "spk_5", "to": "spk_0", "term": "anh"}]}, "cells[0].from"),
        ({"version": 3, "cells": [{"from": "spk_0", "to": "spk_7", "term": "anh"}]}, "cells[0].to"),
        ({"version": 3, "self_terms": {"spk_9": "tôi"}}, "self_terms.spk_9"),
        ({"version": 3, "cells": [{"from": "spk_0", "to": "spk_0", "term": "tôi"}]}, None),
        ({"version": 3, "cells": [{"from": "spk_0", "to": "spk_1", "term": "x" * 21}]}, None),
        ({"version": 3, "cells": [{"from": "spk_0", "to": "spk_1", "term": "  "}]}, None),
        ({"cells": []}, None),
        ({"version": 3, "approved": True}, None),
    ],
)
def test_put_matrix_validation(
    client: TestClient, owner: Any, make_job: Callable[..., str], body: dict[str, Any], field: str | None
) -> None:
    job_id = seed_review_job(make_job, owner)
    res = client.put(_url(job_id), json=body)
    assert res.status_code == 400, res.text
    assert res.json()["error"]["code"] == "VALIDATION_ERROR"
    if field:
        assert field in [item["field"] for item in res.json()["error"]["details"]["fields"]]


# ---- approve ----
def test_approve_awaiting_speakers_queues_translate(
    client: TestClient,
    owner: Any,
    make_job: Callable[..., str],
    stage_calls: list[tuple[str, str, int]],
    redis_client: Any,
) -> None:
    job_id = seed_review_job(
        make_job, owner, status="awaiting_speakers", translated=False, with_tts=False, approved=False
    )
    res = client.post(_url(job_id, "/approve"), json={"version": 3})
    assert res.status_code == 202, res.text
    body = res.json()
    assert body["job_id"] == job_id and body["status"] == "queued" and body["next_stage"] == "translate"
    assert body["approved_version"] == 3
    with session_scope() as db:
        matrix = db.get(JobAddressMatrix, job_id)
        assert matrix is not None and matrix.approved_version == 3 and matrix.approved_at is not None
    assert stream_events(redis_client, job_id, "address_matrix.updated")[-1]["reason"] == "approved"


@pytest.mark.usefixtures("gpu_online")
def test_approve_translated_job_retranslates_stale(
    client: TestClient,
    owner: Any,
    make_job: Callable[..., str],
    enqueued: list[Any],  # noqa: F811
) -> None:
    job_id = seed_review_job(make_job, owner)
    client.put(_url(job_id), json={"version": 3, "self_terms": {"spk_1": "em"}})
    with session_scope() as db:
        seg = db.get(Segment, (job_id, 4))
        assert seg is not None
        seg.vi_edited = True
    res = client.post(_url(job_id, "/approve"), json={"version": 4})
    assert res.status_code == 202, res.text
    body = res.json()
    assert body["status"] == "awaiting_review" and body["approved_version"] == 4
    assert body["kept_manual_edits"] == 1
    assert len(body["tasks"]) == 1 and body["tasks"][0]["segments"] == 3
    with session_scope() as db:
        task = db.get(Task, body["tasks"][0]["task_id"])
        assert task is not None and task.action == "retranslate" and task.params["segments"] == [2, 4, 6]
        # Câu sửa tay chỉ được đổi xưng hô, giữ lời người dùng (docs/adr/1033).
        assert task.params["readdress"] == {"seg_00004": True}
    assert len(enqueued) == 1
    segments = _segments(job_id)
    assert segments[4].vi_edited is True and segments[4].vi_stale is True


def test_approve_errors(client: TestClient, owner: Any, make_job: Callable[..., str]) -> None:
    job_id = seed_review_job(make_job, owner)
    conflict = client.post(_url(job_id, "/approve"), json={"version": 9})
    assert conflict.status_code == 409 and conflict.json()["error"]["code"] == "VERSION_CONFLICT"
    assert client.post(_url(job_id, "/approve"), json={}).status_code == 400
    failed = seed_review_job(make_job, owner, status="failed")
    res = client.post(_url(failed, "/approve"), json={"version": 3})
    assert res.status_code == 422 and res.json()["error"]["details"]["field"] == "status"
    busy = seed_review_job(make_job, owner, status="running")
    res = client.post(_url(busy, "/approve"), json={"version": 3})
    assert res.status_code == 409 and res.json()["error"]["code"] == "JOB_BUSY"


def test_put_matrix_gender_swaps_terms(
    client: TestClient, owner: Any, make_job: Callable[..., str], redis_client: Any
) -> None:
    """docs/adr/1036: sửa giới tính thì từ người khác gọi nhân vật đó và từ tự xưng đổi theo, câu của cặp đổi
    bị stale; ô gửi cùng body ghi đè kết quả đổi."""
    job_id = seed_review_job(make_job, owner)
    with session_scope() as db:
        job = db.get(Job, job_id)
        assert job is not None
        job.story = {"characters": {"SPK_0": {"gender": "male", "age_group": "older"}}}
    res = client.put(
        _url(job_id),
        json={
            "version": 3,
            "genders": {"spk_0": "female", "spk_1": "female"},
            "cells": [{"from": "spk_0", "to": "spk_1", "term": "em"}],
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    cells = {(c["from"], c["to"]): c for c in body["cells"]}
    # Nhân vật 2 gọi Lão Trương "ông" -> "bà" (cả gợi ý, không tính là sửa tay).
    assert cells[("spk_1", "spk_0")] | {"line_count": 0} == {
        "from": "spk_1",
        "to": "spk_0",
        "term": "bà",
        "suggested_term": "bà",
        "edited": False,
        "line_count": 0,
    }
    # "anh" -> "chị" bị ô gửi cùng ghi đè thành "em".
    assert cells[("spk_0", "spk_1")]["term"] == "em" and cells[("spk_0", "spk_1")]["suggested_term"] == "chị"
    assert body["self_terms"] == {"spk_0": "tôi", "spk_1": "tôi"}
    speakers = {s["id"]: s for s in body["speakers"]}
    assert speakers["spk_0"]["relation"]["gender"] == "female"
    assert speakers["spk_1"]["relation"]["gender"] == "female"
    assert body["stale_segments"] == 5
    with session_scope() as db:
        job = db.get(Job, job_id)
        assert job is not None
        assert job.story == {"characters": {"SPK_0": {"gender": "female", "age_group": "older"}}}
        stored = {sp.label: sp for sp in db.query(Speaker).filter(Speaker.job_id == job_id)}
        assert stored["SPK_0"].relation == {
            "age_group": "older",
            "gender": "female",
            "role": None,
            "gender_by_user": True,
        }
        assert stored["SPK_0"].gender == "female"
    updated = stream_events(redis_client, job_id, "speaker.updated")
    assert sorted(e["speaker_id"] for e in updated) == ["spk_0", "spk_1"]

    # Đặt lại đúng giới tính đang có: không đổi gì, không stale thêm.
    again = client.put(_url(job_id), json={"version": 4, "genders": {"spk_0": "female"}})
    assert again.status_code == 200 and again.json()["stale_segments"] == 0


def test_put_matrix_gender_validation(client: TestClient, owner: Any, make_job: Callable[..., str]) -> None:
    job_id = seed_review_job(make_job, owner)
    res = client.put(_url(job_id), json={"version": 3, "genders": {"spk_9": "male"}})
    assert res.status_code == 400
    res = client.put(_url(job_id), json={"version": 3, "genders": {"spk_0": "other"}})
    assert res.status_code == 400
