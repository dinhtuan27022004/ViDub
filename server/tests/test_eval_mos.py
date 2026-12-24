"""Khảo sát MOS: /eval/mos/*, DELETE /admin/eval/mos/responses/{code} và các script app.eval (Hợp đồng
API, Eval MOS)."""

from __future__ import annotations

import csv
import io
import json
import math
import random
import statistics
import subprocess
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core import storage
from app.db.models import AdminAuditLog, MosItem, MosRating, MosSession, MosSet
from app.db.session import session_scope, unique_id
from app.eval import build_mos_set, close_set, delete_session, mos
from app.ids import SYSTEM_USER_ID, response_code
from app.schemas.eval import DEFAULT_MOS_CRITERIA
from app.users._common import ScriptError
from tests.conftest import Account

SETS = "/api/v1/eval/mos/sets"
SESSIONS = "/api/v1/eval/mos/sessions"
RESULTS = "/api/v1/eval/mos/results"
ITEMS = "/api/v1/eval/mos/items"
RESPONSES = "/api/v1/admin/eval/mos/responses"


@dataclass
class SeededSet:
    set_id: str
    items: dict[str, MosItem]  # item_id -> item (detached)
    systems: list[str]
    sentences: int


def seed_set(
    *,
    systems: tuple[str, ...] = ("human_ref", "indextts2_vi_m2", "f5tts_vi_m2"),
    sentences: int = 6,
    video_systems: tuple[str, ...] = ("indextts2_vi_m2",),
    status: str = "open",
    min_respondents: int | None = 2,
    name: str = "Bộ chính v1",
) -> SeededSet:
    """Bộ MOS đủ (câu × hệ thống) với file giả trong /data/eval/mos/{set_id}/."""
    items: dict[str, MosItem] = {}
    with session_scope() as db:
        set_id = unique_id(db, MosSet)
        db.add(
            MosSet(
                id=set_id,
                name=name,
                status=status,
                main=True,
                min_respondents=min_respondents,
                target_respondents=4,
                criteria=[criterion.model_dump(mode="json") for criterion in DEFAULT_MOS_CRITERIA],
            )
        )
        db.flush()
        for sentence in range(sentences):
            for system in systems:
                item_id = unique_id(db, MosItem)
                audio = storage.mos_item_audio_path(set_id, item_id)
                reference = storage.mos_item_reference_path(set_id, item_id)
                storage.atomic_write_bytes(audio, b"RIFF" + item_id.encode() + b"\x00" * 64)
                storage.atomic_write_bytes(reference, b"RIFF-ref" + b"\x00" * 32)
                video_rel = None
                if system in video_systems:
                    video = storage.mos_item_video_path(set_id, item_id)
                    storage.atomic_write_bytes(video, b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 40)
                    video_rel = storage.rel_to_data(video)
                item = MosItem(
                    id=item_id,
                    set_id=set_id,
                    system=system,
                    audio_path=storage.rel_to_data(audio),
                    reference_path=storage.rel_to_data(reference),
                    video_path=video_rel,
                    text_vi=f"Câu số {sentence + 1}",
                    src_job_id=None,
                    src_seg_idx=None,
                )
                db.add(item)
                db.flush()
                db.expunge(item)
                items[item_id] = item
    return SeededSet(set_id=set_id, items=items, systems=list(systems), sentences=sentences)


def _code(response: Any) -> str:
    return str(response.json()["error"]["code"])


def _rate_all(client: TestClient, session: dict[str, Any], seeded: SeededSet, score: int) -> Any:
    ratings = []
    for entry in session["items"]:
        item = seeded.items[entry["item_id"]]
        ratings.append(
            {
                "item_id": item.id,
                "naturalness": score,
                "similarity": score,
                "sync": score if item.video_path else None,
            }
        )
    return client.post(f"{SESSIONS}/{session['session_id']}/ratings", json={"ratings": ratings})


@pytest.fixture
def admin_client(
    client: TestClient, make_admin: Callable[..., Account], login_admin: Callable[..., str]
) -> TestClient:
    login_admin(client, make_admin())
    return client


# ---- Chia bài ----
def test_assign_items_latin_square() -> None:
    systems = ["human_ref", "a_m2", "b_m2"]
    items = [
        MosItem(id=f"mi_{s}_{system}", system=system, text_vi=f"Câu {s}", src_job_id=None, src_seg_idx=None)
        for s in range(6)
        for system in systems
    ]
    seen: Counter[str] = Counter()
    for index in range(3):
        order = mos.assign_items(items, session_index=index, items_per_session=6, rng=random.Random(index))
        chosen = [next(item for item in items if item.id == item_id) for item_id in order]
        assert len(order) == 6
        assert len({item.text_vi for item in chosen}) == 6  # mỗi câu một lần
        assert Counter(item.system for item in chosen) == dict.fromkeys(systems, 2)
        seen.update(order)
    # Ba phiên liên tiếp phủ đủ mọi ô (câu, hệ thống) đúng một lần.
    assert len(seen) == 18
    assert set(seen.values()) == {1}


def test_score_formula() -> None:
    values = [4, 5, 3, 4, 4]
    result = mos.score(values)
    assert result is not None
    assert result.mean == 4.0
    expected = 1.96 * statistics.stdev(values) / math.sqrt(len(values))
    assert result.ci95 == round(expected, 2)
    single = mos.score([3])
    assert single is not None and single.ci95 == 0.0
    assert mos.score([]) is None


# ---- Quản trị: danh sách bộ ----
def test_list_sets(
    client: TestClient,
    make_user: Callable[..., Account],
    login_user: Callable[..., str],
    api_key_headers: dict[str, str],
) -> None:
    seeded = seed_set()
    closed = seed_set(status="closed", name="Bộ thử nghiệm", min_respondents=None, systems=("a_m1", "b_m2"))
    assert client.get(SETS).status_code == 401
    response = client.get(SETS, headers=api_key_headers)
    assert response.status_code == 200
    items = {item["id"]: item for item in response.json()["items"]}
    main = items[seeded.set_id]
    assert main == {
        "id": seeded.set_id,
        "name": "Bộ chính v1",
        "status": "open",
        "main": True,
        "systems": ["human_ref", "f5tts_vi_m2", "indextts2_vi_m2"],
        "sentences": 6,
        "items": 18,
        "items_per_session": 6,
        "raters": 0,
        "ratings": 0,
        "min_raters": 2,
        "target_raters": 4,
        "link": f"/eval/{seeded.set_id}",
        "created_at": main["created_at"],
        "closed_at": None,
    }
    assert items[closed.set_id]["status"] == "closed"
    assert items[closed.set_id]["min_raters"] is None
    login_user(client, make_user())
    assert client.get(SETS).status_code == 403


# ---- Phiên chấm ----
def test_create_and_resume_session(client: TestClient) -> None:
    seeded = seed_set()
    response = client.post(SESSIONS, json={"set_id": seeded.set_id, "rater_name": " Hội đồng 1 "})
    assert response.status_code == 201, response.text
    body = response.json()
    session_id = body["session_id"]
    assert response.headers["location"] == f"/api/v1/eval/mos/sessions/{session_id}"
    assert body["response_code"] == response_code(session_id)
    assert body["set_id"] == seeded.set_id
    assert body["total"] == 6
    assert body["rated_item_ids"] == []
    assert [criterion["key"] for criterion in body["criteria"]] == ["naturalness", "similarity", "sync"]
    assert "only_with_video" not in body["criteria"][0]
    assert body["criteria"][2]["only_with_video"] is True
    raw = json.dumps(body)
    for system in seeded.systems:
        assert system not in raw  # chấm mù
    texts = [entry["text_vi"] for entry in body["items"]]
    assert len(set(texts)) == 6
    first = body["items"][0]
    assert first["audio_url"] == f"/api/v1/eval/mos/items/{first['item_id']}/audio?session={session_id}"
    assert first["reference_url"].endswith("&kind=reference")
    for entry in body["items"]:
        has_video = seeded.items[entry["item_id"]].video_path is not None
        assert (entry["video_url"] is not None) == has_video

    rated = body["items"][0]
    item = seeded.items[rated["item_id"]]
    save = client.post(
        f"{SESSIONS}/{session_id}/ratings",
        json={"ratings": [{"item_id": item.id, "naturalness": 4, "sync": 4 if item.video_path else None}]},
    )
    assert save.status_code == 200, save.text
    resumed = client.get(f"{SESSIONS}/{session_id}")
    assert resumed.status_code == 200
    resumed_body = resumed.json()
    assert resumed_body["rater_name"] == "Hội đồng 1"
    assert resumed_body["rated_item_ids"] == [item.id]
    assert [entry["item_id"] for entry in resumed_body["items"]] == [
        entry["item_id"] for entry in body["items"]
    ]
    assert _code(client.get(f"{SESSIONS}/mos_00000000")) == "MOS_SESSION_NOT_FOUND"
    assert _code(client.get(f"{SESSIONS}/khong-hop-le")) == "MOS_SESSION_NOT_FOUND"


def test_create_session_errors(client: TestClient) -> None:
    closed = seed_set(status="closed")
    response = client.post(SESSIONS, json={"set_id": closed.set_id})
    assert response.status_code == 409
    assert _code(response) == "MOS_SET_CLOSED"
    missing = client.post(SESSIONS, json={"set_id": "set_00000000"})
    assert missing.status_code == 400
    assert missing.json()["error"]["details"]["fields"][0]["field"] == "set_id"
    assert client.post(SESSIONS, json={}).status_code == 400
    open_set = seed_set()
    assert client.post(SESSIONS, json={"set_id": open_set.set_id, "rater_name": "x" * 41}).status_code == 400


def test_set_status_public(client: TestClient) -> None:
    open_set = seed_set()
    closed = seed_set(status="closed")
    response = client.get(f"/api/v1/eval/mos/sets/{open_set.set_id}/status")
    assert response.status_code == 200
    assert response.json() == {"set_id": open_set.set_id, "status": "open"}
    assert client.get(f"/api/v1/eval/mos/sets/{closed.set_id}/status").json()["status"] == "closed"
    for bad in ("set_00000000", "set_0avz7tkq.", "SET_0AVZ7TKQ", "khong-phai-ma"):
        missing = client.get(f"/api/v1/eval/mos/sets/{bad}/status")
        assert missing.status_code == 400, bad
        assert _code(missing) == "VALIDATION_ERROR"
        assert missing.json()["error"]["details"]["fields"][0]["field"] == "set_id"


def test_sessions_rotate_latin_rows(client: TestClient) -> None:
    seeded = seed_set()
    seen: Counter[str] = Counter()
    for _ in range(3):
        body = client.post(SESSIONS, json={"set_id": seeded.set_id}).json()
        systems = Counter(seeded.items[entry["item_id"]].system for entry in body["items"])
        assert systems == dict.fromkeys(seeded.systems, 2)
        seen.update(entry["item_id"] for entry in body["items"])
    assert len(seen) == 18


def test_ratings_overwrite_and_validation(client: TestClient) -> None:
    seeded = seed_set()
    body = client.post(SESSIONS, json={"set_id": seeded.set_id}).json()
    session_id = body["session_id"]
    entries = [seeded.items[entry["item_id"]] for entry in body["items"]]
    with_video = next(item for item in entries if item.video_path)
    without_video = next(item for item in entries if item.video_path is None)
    url = f"{SESSIONS}/{session_id}/ratings"

    response = client.post(
        url,
        json={
            "ratings": [
                {"item_id": with_video.id, "naturalness": 4, "similarity": 3, "sync": 4,
                 "comment": "Cuối câu hơi nhanh"},
                {"item_id": without_video.id, "naturalness": 3, "similarity": 3, "sync": None,
                 "comment": None},
            ]
        },
    )  # fmt: skip
    assert response.status_code == 200, response.text
    assert response.json() == {"session_id": session_id, "saved": 2, "rated": 2, "remaining": 4}
    again = client.post(url, json={"ratings": [{"item_id": with_video.id, "naturalness": 2, "sync": 1}]})
    assert again.json() == {"session_id": session_id, "saved": 1, "rated": 2, "remaining": 4}
    with session_scope() as db:
        rating = db.get(MosRating, (session_id, with_video.id))
        assert rating is not None
        assert (rating.naturalness, rating.similarity, rating.sync, rating.comment) == (2, None, 1, None)

    foreign = next(item for item in seeded.items.values() if item.id not in {e.id for e in entries})
    bad = client.post(url, json={"ratings": [{"item_id": foreign.id, "naturalness": 3}]})
    assert bad.status_code == 400
    assert bad.json()["error"]["details"]["fields"] == [
        {"field": "ratings[0].item_id", "issue": "Bài nghe không thuộc phiên này"}
    ]
    sync_missing = client.post(url, json={"ratings": [{"item_id": with_video.id, "naturalness": 3}]})
    assert sync_missing.json()["error"]["details"]["fields"][0]["field"] == "ratings[0].sync"
    sync_extra = client.post(
        url, json={"ratings": [{"item_id": without_video.id, "naturalness": 3, "sync": 2}]}
    )
    assert sync_extra.status_code == 400
    assert (
        client.post(url, json={"ratings": [{"item_id": without_video.id, "naturalness": 6}]}).status_code
        == 400
    )
    assert client.post(url, json={"ratings": []}).status_code == 400
    duplicate = {"item_id": without_video.id, "naturalness": 3}
    assert client.post(url, json={"ratings": [duplicate, duplicate]}).status_code == 400
    missing = client.post(f"{SESSIONS}/mos_00000000/ratings", json={"ratings": [duplicate]})
    assert _code(missing) == "MOS_SESSION_NOT_FOUND"

    # Bộ đã đóng vẫn nhận điểm của phiên đã tạo.
    assert close_set.set_status(seeded.set_id, reopen=False) == 0
    still = client.post(url, json={"ratings": [{"item_id": without_video.id, "naturalness": 5}]})
    assert still.status_code == 200
    assert client.get(f"{SESSIONS}/{session_id}").status_code == 200


def test_item_media(client: TestClient) -> None:
    seeded = seed_set()
    body = client.post(SESSIONS, json={"set_id": seeded.set_id}).json()
    session_id = body["session_id"]
    entries = [seeded.items[entry["item_id"]] for entry in body["items"]]
    with_video = next(item for item in entries if item.video_path)
    without_video = next(item for item in entries if item.video_path is None)
    url = f"{ITEMS}/{with_video.id}/audio"

    sample = client.get(url, params={"session": session_id})
    assert sample.status_code == 200
    assert sample.headers["content-type"] == "audio/wav"
    assert sample.headers["cache-control"] == "private, max-age=3600"
    assert sample.headers["content-disposition"] == f'inline; filename="{with_video.id}.wav"'
    assert sample.content.startswith(b"RIFF" + with_video.id.encode())
    reference = client.get(url, params={"session": session_id, "kind": "reference"})
    assert reference.content.startswith(b"RIFF-ref")
    video = client.get(url, params={"session": session_id, "kind": "video"})
    assert video.status_code == 200
    assert video.headers["content-type"] == "video/mp4"
    assert video.headers["content-disposition"] == f'inline; filename="{with_video.id}.mp4"'
    for system in seeded.systems:
        assert system not in json.dumps(dict(sample.headers))
    partial = client.get(url, params={"session": session_id}, headers={"Range": "bytes=0-3"})
    assert partial.status_code == 206
    assert partial.content == b"RIFF"

    no_video = client.get(
        f"{ITEMS}/{without_video.id}/audio", params={"session": session_id, "kind": "video"}
    )
    assert _code(no_video) == "OUTPUT_NOT_FOUND"
    foreign = next(item for item in seeded.items.values() if item.id not in {e.id for e in entries})
    assert (
        _code(client.get(f"{ITEMS}/{foreign.id}/audio", params={"session": session_id})) == "OUTPUT_NOT_FOUND"
    )
    assert _code(client.get(url, params={"session": "mos_00000000"})) == "MOS_SESSION_NOT_FOUND"
    assert client.get(url).status_code == 400
    assert client.get(url, params={"session": session_id, "kind": "other"}).status_code == 400


# ---- Kết quả ----
def test_results_json_and_csv(
    client: TestClient,
    admin_client: TestClient,
) -> None:
    seeded = seed_set(min_respondents=3)
    sessions = []
    for score in (4, 2):
        body = client.post(SESSIONS, json={"set_id": seeded.set_id}).json()
        assert _rate_all(client, body, seeded, score).status_code == 200
        sessions.append(body)

    response = admin_client.get(RESULTS, params={"set_id": seeded.set_id})
    assert response.status_code == 200, response.text
    results = response.json()
    assert results["set_id"] == seeded.set_id
    assert results["status"] == "open"
    assert results["raters"] == 2
    assert results["ratings"] == 12
    assert results["min_raters"] == 3
    assert results["enough_raters"] is False
    by_system = {item["system"]: item for item in results["systems"]}
    assert [item["system"] for item in results["systems"]] == ["human_ref", "f5tts_vi_m2", "indextts2_vi_m2"]
    expected = {"mean": 3.0, "ci95": round(1.96 * statistics.stdev([4, 4, 2, 2]) / 2, 2)}
    assert by_system["human_ref"] == {"system": "human_ref", "n": 4, "naturalness": expected,
                                      "similarity": None, "sync": None}  # fmt: skip
    assert by_system["indextts2_vi_m2"]["similarity"] == expected
    assert by_system["indextts2_vi_m2"]["sync"] == expected
    assert by_system["f5tts_vi_m2"]["sync"] is None

    csv_response = admin_client.get(RESULTS, params={"set_id": seeded.set_id, "format": "csv"})
    assert csv_response.status_code == 200
    assert csv_response.headers["content-type"] == "text/csv; charset=utf-8"
    assert csv_response.headers["content-disposition"] == f'attachment; filename="mos_{seeded.set_id}.csv"'
    rows = list(csv.reader(io.StringIO(csv_response.text)))
    assert rows[0] == [
        "system", "n", "naturalness_mean", "naturalness_ci95", "similarity_mean", "similarity_ci95",
        "sync_mean", "sync_ci95",
    ]  # fmt: skip
    ci = f"{expected['ci95']:.2f}"
    assert rows[1] == ["human_ref", "4", "3.00", ci, "", "", "", ""]
    assert rows[3] == ["indextts2_vi_m2", "4", "3.00", ci, "3.00", ci, "3.00", ci]

    assert admin_client.get(RESULTS, params={"set_id": "set_00000000"}).status_code == 400
    assert admin_client.get(RESULTS).status_code == 400
    assert admin_client.get(RESULTS, params={"set_id": seeded.set_id, "format": "xml"}).status_code == 400


def test_raters_count_only_sessions_with_ratings(client: TestClient, admin_client: TestClient) -> None:
    """Phiên mở link rồi bỏ đi (chưa nộp điểm nào) không tính là người đã tham gia."""
    seeded = seed_set(min_respondents=1)
    rated = client.post(SESSIONS, json={"set_id": seeded.set_id}).json()
    client.post(SESSIONS, json={"set_id": seeded.set_id})  # bỏ dở, chưa chấm bài nào
    first = seeded.items[rated["items"][0]["item_id"]]
    saved = client.post(
        f"{SESSIONS}/{rated['session_id']}/ratings",
        json={"ratings": [{"item_id": first.id, "naturalness": 4, "sync": 4 if first.video_path else None}]},
    )
    assert saved.status_code == 200, saved.text
    sets = {item["id"]: item for item in admin_client.get(SETS).json()["items"]}
    assert sets[seeded.set_id]["raters"] == 1
    assert sets[seeded.set_id]["ratings"] == 1
    results = admin_client.get(RESULTS, params={"set_id": seeded.set_id}).json()
    assert results["raters"] == 1
    assert results["ratings"] == 1
    assert results["enough_raters"] is True


def test_results_without_min_raters(admin_client: TestClient) -> None:
    seeded = seed_set(min_respondents=None)
    body = admin_client.get(RESULTS, params={"set_id": seeded.set_id}).json()
    assert body["enough_raters"] is True
    assert body["raters"] == 0
    assert all(item["n"] == 0 and item["naturalness"] is None for item in body["systems"])


def test_results_require_admin(
    client: TestClient, make_user: Callable[..., Account], login_user: Callable[..., str]
) -> None:
    seeded = seed_set()
    assert client.get(RESULTS, params={"set_id": seeded.set_id}).status_code == 401
    login_user(client, make_user())
    assert client.get(RESULTS, params={"set_id": seeded.set_id}).status_code == 403


# ---- Xoá lượt trả lời ----
def test_delete_response_by_code(client: TestClient, admin_client: TestClient) -> None:
    seeded = seed_set()
    body = client.post(SESSIONS, json={"set_id": seeded.set_id}).json()
    assert _rate_all(client, body, seeded, 4).status_code == 200
    code = body["response_code"]
    response = admin_client.delete(f"{RESPONSES}/{code.replace('-', '').lower()}")
    assert response.status_code == 204, response.text
    with session_scope() as db:
        assert db.get(MosSession, body["session_id"]) is None
        assert db.scalar(select(func.count()).select_from(MosRating)) == 0
        log = db.scalars(select(AdminAuditLog).where(AdminAuditLog.action == "mos.response_delete")).one()
        assert log.target == code
        assert log.before == {"response_code": code, "ratings_deleted": 6}
        assert log.target_user_id is None
    assert _code(client.get(f"{SESSIONS}/{body['session_id']}")) == "MOS_SESSION_NOT_FOUND"
    again = admin_client.delete(f"{RESPONSES}/{code}")
    assert again.status_code == 404
    assert _code(again) == "MOS_SESSION_NOT_FOUND"
    bad = admin_client.delete(f"{RESPONSES}/5Q8W-2E3")
    assert bad.status_code == 400
    assert bad.json()["error"]["details"]["fields"][0]["field"] == "response_code"


def test_delete_response_requires_admin(
    client: TestClient, make_user: Callable[..., Account], login_user: Callable[..., str]
) -> None:
    assert client.delete(f"{RESPONSES}/5Q8W-2E3R").status_code == 401
    login_user(client, make_user())
    assert client.delete(f"{RESPONSES}/5Q8W-2E3R").status_code == 403


# ---- Script ----
def test_delete_session_cli(client: TestClient, capsys: pytest.CaptureFixture[str]) -> None:
    seeded = seed_set()
    first = client.post(SESSIONS, json={"set_id": seeded.set_id}).json()
    second = client.post(SESSIONS, json={"set_id": seeded.set_id}).json()
    assert _rate_all(client, first, seeded, 3).status_code == 200
    assert delete_session.main([first["response_code"]]) == 0
    assert f"Đã xoá phiên {first['session_id']} (6 điểm)" in capsys.readouterr().out
    assert delete_session.main([second["session_id"]]) == 0
    assert delete_session.main([second["session_id"]]) == 1
    assert delete_session.main(["khong-hop-le"]) == 1
    with session_scope() as db:
        logs = db.scalars(select(AdminAuditLog).where(AdminAuditLog.action == "mos.response_delete")).all()
        assert {log.actor_id for log in logs} == {SYSTEM_USER_ID}
        assert len(logs) == 2


def test_close_set_cli(db_reset: Any, capsys: pytest.CaptureFixture[str]) -> None:
    seeded = seed_set()
    assert close_set.main([seeded.set_id]) == 0
    with session_scope() as db:
        mos_set = db.get(MosSet, seeded.set_id)
        assert mos_set is not None
        assert mos_set.status == "closed"
        assert mos_set.closed_at is not None
    assert close_set.main([seeded.set_id, "--reopen"]) == 0
    with session_scope() as db:
        mos_set = db.get(MosSet, seeded.set_id)
        assert mos_set is not None
        assert (mos_set.status, mos_set.closed_at) == ("open", None)
    assert close_set.main(["set_00000000"]) == 1
    assert close_set.main(["sai"]) == 1


def _tone(path: Path, seconds: float, frequency: int = 220, *, video: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-nostdin", "-loglevel", "error", "-y"]
    if video:
        cmd += ["-f", "lavfi", "-i", "testsrc=size=64x64:rate=5", "-f", "lavfi", "-i",
                f"sine=frequency={frequency}:sample_rate=24000", "-t", str(seconds), "-c:v", "libx264",
                "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)]  # fmt: skip
    else:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency={frequency}:sample_rate=24000", "-t", str(seconds),
                str(path)]  # fmt: skip
    subprocess.run(cmd, check=True)


def _bench_inputs(sentences: int = 4) -> None:
    """Run và suite giả: 4 câu × (human_ref + 1 hệ thống), hệ thống có video ở mọi câu."""
    run_dir = storage.bench_run_dir("brun_test0001")
    suite_dir = storage.bench_suite_dir("mos_v1")
    lines = []
    rows = [["item_id", "system_key", "text_vi", "video"]]
    for n in range(sentences + 1):
        item = f"mos_{n:03d}"
        _tone(suite_dir / "human" / f"{item}.wav", 1.0, 300)
        _tone(suite_dir / "refs" / f"{item}.wav", 1.0, 400)
        lines.append(json.dumps({"item_id": item, "text_vi": f"Câu {n}", "ref_audio": f"refs/{item}.wav",
                                 "human_ref": f"human/{item}.wav"}))  # fmt: skip
        if n < sentences:  # câu cuối thiếu audio hệ thống nên không được chọn
            _tone(run_dir / "audio" / "indextts2_vi_m2" / f"{item}.wav", 1.0, 500)
            _tone(run_dir / "clips" / f"{item}.mp4", 1.0, 500, video=True)
        rows.append([item, "indextts2_vi_m2", f"Câu {n}", f"clips/{item}.mp4"])
    (suite_dir / "manifest.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    with (run_dir / "mos_candidates.csv").open("w", encoding="utf-8", newline="") as handle:
        csv.writer(handle).writerows(rows)


def _args(**overrides: Any) -> build_mos_set.BuildMosSetArgs:
    values: dict[str, Any] = {
        "name": "Bộ thử",
        "run_id": "brun_test0001",
        "suite": "mos_v1",
        "systems": None,
        "sentences": 4,
        "items_per_session": 4,
        "main": True,
        "min_raters": 20,
        "target_raters": 24,
        "seed": 42,
        "dry_run": False,
    }
    values.update(overrides)
    return build_mos_set.BuildMosSetArgs(**values)


def test_build_mos_set(db_reset: Any, capsys: pytest.CaptureFixture[str]) -> None:
    _bench_inputs()
    dry = build_mos_set.build_mos_set(_args(dry_run=True))
    assert dry.items == 8
    assert dry.systems == ("human_ref", "indextts2_vi_m2")
    with session_scope() as db:
        assert db.scalar(select(func.count()).select_from(MosSet)) == 0

    built = build_mos_set.build_mos_set(_args())
    assert built.items == 8
    with session_scope() as db:
        mos_set = db.get(MosSet, built.set_id)
        assert mos_set is not None
        assert (mos_set.status, mos_set.main, mos_set.min_respondents) == ("open", True, 20)
        assert [entry["key"] for entry in mos_set.criteria] == ["naturalness", "similarity", "sync"]
        items = db.scalars(select(MosItem).where(MosItem.set_id == built.set_id)).all()
        assert Counter(item.system for item in items) == {"human_ref": 4, "indextts2_vi_m2": 4}
        assert {item.text_vi for item in items} == {"Câu 0", "Câu 1", "Câu 2", "Câu 3"}
        for item in items:
            assert storage.resolve_in_data(item.audio_path).is_file()
            assert storage.resolve_in_data(item.reference_path).is_file()
            assert (item.video_path is not None) == (item.system == "indextts2_vi_m2")
            assert "indextts" not in item.audio_path and "human" not in item.audio_path
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=sample_rate,channels", "-of", "json",
         str(storage.resolve_in_data(items[0].audio_path))],
        capture_output=True, check=True,
    )  # fmt: skip
    stream = json.loads(probe.stdout)["streams"][0]
    assert (stream["sample_rate"], stream["channels"]) == ("24000", 1)

    # Lỗi đầu vào.
    with pytest.raises(ValueError, match="chia hết"):
        build_mos_set.build_mos_set(_args(sentences=3, items_per_session=3))
    with pytest.raises(ValueError, match="cần 5"):
        build_mos_set.build_mos_set(_args(sentences=5, items_per_session=5, systems=("indextts2_vi_m2",)))
    with pytest.raises(ValueError, match="Không có run"):
        build_mos_set.build_mos_set(_args(run_id="brun_khongco"))
    with pytest.raises(ValueError, match="Không có audio"):
        build_mos_set.build_mos_set(_args(systems=("f5tts_vi_m2",)))
    with pytest.raises(ScriptError, match="Không có run"):
        build_mos_set.main(["--name", "X", "--run", "brun_khongco", "--suite", "mos_v1"])


def test_build_mos_set_cli_main_flag_and_cleanup(
    db_reset: Any, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    _bench_inputs()
    old_main = seed_set(name="Bộ cũ")  # seed_set đặt main=True
    argv = ["--name", "Bộ chính v2", "--run", "brun_test0001", "--suite", "mos_v1", "--sentences", "4",
            "--items-per-session", "4", "--main"]  # fmt: skip
    assert build_mos_set.main([*argv, "--dry-run"]) == 0
    assert "Kế hoạch (chưa ghi gì): 4 câu × 2 hệ thống = 8 bài" in capsys.readouterr().out

    # Lỗi giữa chừng: không để lại dòng nào hay thư mục /data/eval/mos/{set_id}/.
    def broken(src: Path, dst: Path, lufs: float = -16.0) -> None:
        raise ValueError("ffmpeg lỗi: hỏng")

    with monkeypatch.context() as patch:
        patch.setattr(build_mos_set, "normalize_video", broken)
        with pytest.raises(ScriptError, match="ffmpeg lỗi"):
            build_mos_set.main(argv)
    with session_scope() as db:
        assert db.scalar(select(func.count()).select_from(MosSet)) == 1
        old = db.get(MosSet, old_main.set_id)
        assert old is not None and old.main is True
    assert [path.name for path in (storage.eval_dir() / "mos").iterdir()] == [old_main.set_id]

    assert build_mos_set.main(argv) == 0
    out = capsys.readouterr().out
    with session_scope() as db:
        new_set = db.scalars(select(MosSet).where(MosSet.name == "Bộ chính v2")).one()
        assert f"Đã tạo {new_set.id}: 4 câu × 2 hệ thống = 8 bài" in out
        assert f"Link khảo sát: /eval/{new_set.id}" in out
        assert new_set.main is True
        old = db.get(MosSet, old_main.set_id)
        assert old is not None and old.main is False  # chỉ một bộ chính cho báo cáo
