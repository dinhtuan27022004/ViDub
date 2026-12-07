"""GET /credits/balance, /credits/ledger, /credits/estimate."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.billing_support import fund, hold_job, set_job, settle_job

Factory = Callable[..., Any]
BALANCE = "/api/v1/credits/balance"
LEDGER = "/api/v1/credits/ledger"
ESTIMATE = "/api/v1/credits/estimate"


def _error(response: Any) -> str:
    return str(response.json()["error"]["code"])


def test_balance(client: TestClient, make_user: Factory, make_job: Factory, login_user: Factory) -> None:
    owner = make_user()
    fund(owner.id, 17)
    hold_job(make_job(owner, duration=290.0))  # 5 credit
    login_user(client, owner)
    response = client.get(BALANCE)
    assert response.status_code == 200
    assert response.json() == {
        "balance": 12,
        "held": 5,
        "minutes_available": 12,
        "credits_per_minute": 1,
        "low_balance": False,
        "low_balance_threshold": 5,
    }


def test_balance_low(client: TestClient, make_user: Factory, login_user: Factory) -> None:
    owner = make_user()
    fund(owner.id, 2)
    login_user(client, owner)
    body = client.get(BALANCE).json()
    assert (body["balance"], body["held"], body["low_balance"], body["minutes_available"]) == (2, 0, True, 2)


def test_ledger_filters(
    client: TestClient, make_user: Factory, make_job: Factory, login_user: Factory
) -> None:
    owner = make_user()
    fund(owner.id, 40)
    failed = make_job(owner, title="Trailer mới", duration=270.0)
    hold_job(failed)
    set_job(failed, status="failed")
    settle_job(failed, "failed")
    login_user(client, owner)
    response = client.get(LEDGER)
    assert response.status_code == 200
    body = response.json()
    assert (body["page"], body["page_size"], body["total"]) == (1, 20, 3)
    newest = body["items"][0]
    assert newest["category"] == "refund" and newest["type"] == "release"
    assert newest["amount"] == 5 and newest["balance_after"] == 40
    assert newest["description"] == "Hoàn credit “Trailer mới” gặp sự cố"
    assert newest["job"] == {"id": failed, "title": "Trailer mới", "run_no": 1}
    assert newest["hold_status"] is None and newest["order_id"] is None and newest["reason"] is None
    assert newest["created_at"].endswith("Z")
    assert "actor" not in newest
    held = body["items"][1]
    assert (held["type"], held["category"], held["hold_status"], held["amount"]) == (
        "hold",
        "usage",
        "released",
        -5,
    )

    refunds = client.get(LEDGER, params={"category": "refund"}).json()
    assert refunds["total"] == 1
    adjustments = client.get(LEDGER, params={"category": "adjustment", "page_size": 1}).json()
    assert adjustments["total"] == 1 and adjustments["items"][0]["reason"] is not None


@pytest.mark.parametrize(
    ("params", "field"),
    [
        ({"category": "nap"}, "category"),
        ({"from": "2026-10-08", "to": "2026-10-01"}, "from"),
        ({"page_size": 101}, "page_size"),
        ({"from": "08/10/2026"}, "from"),
    ],
)
def test_ledger_validation(
    client: TestClient, make_user: Factory, login_user: Factory, params: dict[str, Any], field: str
) -> None:
    login_user(client, make_user())
    response = client.get(LEDGER, params=params)
    assert response.status_code == 400
    fields = {item["field"] for item in response.json()["error"]["details"]["fields"]}
    assert field in fields


def test_ledger_only_own_entries(client: TestClient, make_user: Factory, login_user: Factory) -> None:
    owner = make_user()
    other = make_user()
    fund(other.id, 5)
    login_user(client, owner)
    assert client.get(LEDGER).json()["total"] == 0


# ---- Báo giá ----
def test_estimate_new_video(client: TestClient, make_user: Factory, login_user: Factory) -> None:
    owner = make_user()
    fund(owner.id, 12)
    login_user(client, owner)
    response = client.get(ESTIMATE, params={"duration": 312.48})
    assert response.status_code == 200
    assert response.json() == {
        "kind": "dub",
        "duration": 312.48,
        "minutes": 6,
        "credits_per_minute": 1,
        "credits": 6,
        "free": False,
        "balance": 12,
        "enough": True,
        "shortfall": 0,
        "balance_after": 6,
        "suggested_pack_id": None,
    }


def test_estimate_shortfall_suggests_pack(
    client: TestClient, make_user: Factory, login_user: Factory
) -> None:
    owner = make_user(display_name="Lê Thu Hà")
    fund(owner.id, 2)
    login_user(client, owner)
    body = client.get(ESTIMATE, params={"duration": 312.48}).json()
    assert (body["kind"], body["credits"], body["enough"], body["shortfall"]) == ("dub", 6, False, 4)
    assert body["balance_after"] == 2
    assert body["suggested_pack_id"] == "pack_2d4f6h8k"


def test_estimate_job_rerun(
    client: TestClient, make_user: Factory, make_job: Factory, login_user: Factory
) -> None:
    owner = make_user()
    fund(owner.id, 18)
    job_id = make_job(owner, duration=312.48)
    hold_job(job_id)
    set_job(job_id, status="completed")
    settle_job(job_id, "completed")
    login_user(client, owner)
    new_voice = client.get(
        ESTIMATE,
        params={"job_id": job_id, "from_stage": "tts", "tts_adapter": "mms_tts_vie", "duration_mode": 1},
    )
    assert new_voice.status_code == 200, new_voice.json()
    body = new_voice.json()
    # Cài đặt mặc định của migration: new_voice_policy half -> ceil(6 / 2).
    assert (body["kind"], body["credits"], body["free"], body["balance"], body["balance_after"]) == (
        "new_version",
        3,
        False,
        12,
        9,
    )
    same_voice = client.get(ESTIMATE, params={"job_id": job_id, "from_stage": "tts"}).json()
    assert (same_voice["kind"], same_voice["credits"], same_voice["free"]) == ("rerender", 0, True)
    # Video đã trả: chạy lại từ khâu nào cùng giọng cũng miễn phí (docs/adr/1010).
    retry = client.get(ESTIMATE, params={"job_id": job_id, "from_stage": "asr"}).json()
    assert (retry["kind"], retry["credits"], retry["free"]) == ("rerender", 0, True)


def test_estimate_reuse_hold(
    client: TestClient, make_user: Factory, make_job: Factory, login_user: Factory
) -> None:
    owner = make_user()
    fund(owner.id, 10)
    job_id = make_job(owner, status="awaiting_review")
    hold_job(job_id)
    login_user(client, owner)
    body = client.get(ESTIMATE, params={"job_id": job_id, "from_stage": "tts"}).json()
    assert (body["kind"], body["credits"], body["free"], body["enough"]) == ("reuse_hold", 0, False, True)


def test_estimate_exempt_job_is_free(
    client: TestClient, make_user: Factory, make_job: Factory, login_user: Factory
) -> None:
    owner = make_user()
    job_id = make_job(owner, billing_kind="exempt")
    login_user(client, owner)
    body = client.get(ESTIMATE, params={"job_id": job_id}).json()
    assert (body["credits"], body["free"], body["enough"]) == (0, True, True)


@pytest.mark.parametrize(
    "params",
    [{}, {"duration": 60, "job_id": "job_7k2m9qxa"}, {"duration": 60, "from_stage": "tts"}, {"duration": 0}],
)
def test_estimate_validation(
    client: TestClient, make_user: Factory, login_user: Factory, params: dict[str, Any]
) -> None:
    login_user(client, make_user())
    response = client.get(ESTIMATE, params=params)
    assert response.status_code == 400 and _error(response) == "VALIDATION_ERROR"


def test_estimate_unknown_from_stage(
    client: TestClient, make_user: Factory, make_job: Factory, login_user: Factory
) -> None:
    owner = make_user()
    job_id = make_job(owner)
    login_user(client, owner)
    response = client.get(ESTIMATE, params={"job_id": job_id, "from_stage": "dubbing"})
    assert response.status_code == 400


def test_estimate_too_long(client: TestClient, make_user: Factory, login_user: Factory) -> None:
    login_user(client, make_user())
    response = client.get(ESTIMATE, params={"duration": 1800.5})
    assert response.status_code == 422 and _error(response) == "MEDIA_TOO_LONG"
    assert client.get(ESTIMATE, params={"duration": 1800}).status_code == 200


def test_estimate_other_users_job(
    client: TestClient, make_user: Factory, make_job: Factory, login_user: Factory
) -> None:
    job_id = make_job(make_user())
    login_user(client, make_user())
    for job in (job_id, "job_zzzzzzzz", "khong-phai-id"):
        response = client.get(ESTIMATE, params={"job_id": job})
        assert response.status_code == 404 and _error(response) == "JOB_NOT_FOUND"


@pytest.mark.parametrize(
    ("params", "field"),
    [
        ({"tts_adapter": "khong_co"}, "tts.adapter"),
        ({"tts_adapter": "indextts2_vi", "duration_mode": 3}, "tts.duration_mode"),
        ({"duration_mode": 7}, "tts.duration_mode"),
    ],
)
def test_estimate_invalid_options(
    client: TestClient,
    make_user: Factory,
    make_job: Factory,
    login_user: Factory,
    params: dict[str, Any],
    field: str,
) -> None:
    owner = make_user()
    job_id = make_job(owner)
    login_user(client, owner)
    response = client.get(ESTIMATE, params={"job_id": job_id, "from_stage": "tts", **params})
    assert response.status_code == 422 and _error(response) == "INVALID_OPTIONS"
    assert response.json()["error"]["details"]["field"] == field


def test_credit_routes_require_login(client: TestClient) -> None:
    for path in (BALANCE, LEDGER, f"{ESTIMATE}?duration=60"):
        assert client.get(path).status_code == 401
