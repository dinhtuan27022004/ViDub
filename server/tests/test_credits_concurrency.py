"""Chạy song song và đối soát: giữ tạm không vượt số dư, chốt một lần, xác nhận đơn trùng không cộng hai lần,
chuỗi thao tác ngẫu nhiên luôn qua python -m app.billing.reconcile --check."""

from __future__ import annotations

import random
import threading
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from sqlalchemy import Engine, select, text

from app.billing import reconcile as reconcile_cli
from app.billing import service as billing
from app.billing.providers import SimulatedProvider
from app.core.enums import StageName
from app.credits import reconcile
from app.credits import service as credits
from app.db.models import CreditHold, Job, Order, User
from app.db.session import session_scope
from app.errors import ApiError
from app.schemas.admin import PricingSettingsUpdate
from app.settings import get_settings
from tests.billing_support import balance_of, entries_of, fund, hold_job, ledger_sum, seed_packs, set_job

Factory = Callable[..., Any]
WORKERS = 8


def _run_parallel(count: int, fn: Callable[[int], Any]) -> list[Any]:
    """Chạy fn(i) trên nhiều luồng, bắt đầu cùng lúc; trả kết quả hoặc ngoại lệ của từng lần."""
    barrier = threading.Barrier(count)

    def call(index: int) -> Any:
        barrier.wait()
        try:
            return fn(index)
        except Exception as exc:  # trả về để test kiểm
            return exc

    with ThreadPoolExecutor(max_workers=count) as pool:
        return list(pool.map(call, range(count)))


def test_parallel_holds_cannot_overdraw(make_user: Factory, make_job: Factory) -> None:
    owner = make_user()
    fund(owner.id, 10)
    jobs = [make_job(owner, duration=150.0) for _ in range(WORKERS)]  # mỗi job 3 credit

    results = _run_parallel(WORKERS, lambda i: hold_job(jobs[i]))
    holds = [item for item in results if isinstance(item, str)]
    errors = [item for item in results if isinstance(item, Exception)]
    assert len(holds) == 3
    assert len(errors) == WORKERS - 3
    assert all(isinstance(err, ApiError) and err.code == "INSUFFICIENT_CREDITS" for err in errors)
    assert balance_of(owner.id) == 1 == ledger_sum(owner.id)
    with session_scope() as db:
        assert credits.held_credits(db, owner.id) == 9
        assert reconcile.check(db) == []


def test_parallel_settle_is_idempotent(make_user: Factory, make_job: Factory) -> None:
    owner = make_user()
    fund(owner.id, 10)
    job_id = make_job(owner)
    hold_id = hold_job(job_id)
    outcomes: list[credits.SettleOutcome] = ["completed", "failed", "cancelled", "completed"] * 2

    def settle(index: int) -> str | None:
        with session_scope() as db:
            job = db.get(Job, job_id)
            assert job is not None
            settled = credits.settle_for_job(db, job, outcomes[index])
            return settled.status if settled is not None else None

    results = _run_parallel(WORKERS, settle)
    winners = [item for item in results if item is not None]
    assert len(winners) == 1 and not any(isinstance(item, Exception) for item in results)
    settle_rows = [row for row in entries_of(owner.id) if row["hold_id"] == hold_id and row["type"] != "hold"]
    assert len(settle_rows) == 1
    expected_balance = 10 if winners[0] == "released" else 4
    assert balance_of(owner.id) == expected_balance == ledger_sum(owner.id)


def test_duplicate_confirm_credits_once(make_user: Factory) -> None:
    seed_packs()
    owner = make_user()
    with session_scope() as db:
        user = db.get(User, owner.id)
        assert user is not None
        order_id = billing.create_order(
            db,
            user,
            pack_id="pack_3p5r7t9v",
            method="bank_qr",
            request_key=None,
            provider=SimulatedProvider(),
        ).order.id

    def confirm(_: int) -> str:
        with session_scope() as db:
            order = db.get(Order, order_id)
            assert order is not None
            return billing.confirm_order(db, order, "succeeded", provider=SimulatedProvider()).status

    results = _run_parallel(WORKERS, confirm)
    assert results == ["succeeded"] * WORKERS
    assert balance_of(owner.id) == 100 == ledger_sum(owner.id)
    assert [row["type"] for row in entries_of(owner.id)] == ["purchase"]


def test_parallel_adjust_same_key(make_user: Factory, make_admin: Factory) -> None:
    owner = make_user()
    admin = make_admin()

    def adjust(_: int) -> bool:
        with session_scope() as db:
            return credits.adjust(
                db,
                user_id=owner.id,
                admin_id=admin.id,
                amount=50,
                reason="Bù video lỗi máy chủ",
                idempotency_key="k",
            ).replayed

    results = _run_parallel(WORKERS, adjust)
    assert sorted(results) == [False] + [True] * (WORKERS - 1)
    assert balance_of(owner.id) == 50


def test_parallel_refund_reverses_once(make_user: Factory, make_admin: Factory) -> None:
    seed_packs()
    owner = make_user()
    admin = make_admin()
    with session_scope() as db:
        user = db.get(User, owner.id)
        assert user is not None
        order = billing.create_order(
            db, user, pack_id="pack_4w6x8y0z", method="card", request_key=None, provider=SimulatedProvider()
        ).order
        billing.complete_order(db, order.id, "succeeded", provider_ref="SIM-TEST")
        order_id = order.id

    def refund(_: int) -> int:
        with session_scope() as db:
            actor = db.get(User, admin.id)
            assert actor is not None
            return billing.refund(db, order_id, admin=actor, ip=None).reversal_entry.balance_after

    assert _run_parallel(WORKERS, refund) == [0] * WORKERS
    assert balance_of(owner.id) == 0 == ledger_sum(owner.id)


# ---- Chuỗi thao tác ngẫu nhiên rồi đối soát ----
class _World:
    """Trạng thái giả lập: người dùng, job còn khoản giữ, đơn đã thanh toán."""

    def __init__(self, users: list[str], admin_id: str, make_job: Factory) -> None:
        self.users = users
        self.admin_id = admin_id
        self.make_job = make_job
        self.open_jobs: list[str] = []
        self.paid_orders: list[str] = []


def _op_new_job(world: _World, rng: random.Random) -> None:
    owner = rng.choice(world.users)
    job_id = world.make_job(owner, status="queued", duration=rng.choice([45.0, 150.0, 312.48, 600.0]))
    try:
        if hold_job(job_id) is not None:
            world.open_jobs.append(job_id)
    except ApiError as error:
        if error.code != "INSUFFICIENT_CREDITS":
            raise
        set_job(job_id, status="failed")


def _op_finish_job(world: _World, rng: random.Random) -> None:
    if not world.open_jobs:
        return
    job_id = world.open_jobs.pop(rng.randrange(len(world.open_jobs)))
    outcome: credits.SettleOutcome = rng.choice(["completed", "failed", "cancelled", "deleted"])
    with session_scope() as db:
        job = db.get(Job, job_id)
        assert job is not None
        if outcome != "deleted":
            job.status = outcome
        credits.settle_for_job(db, job, outcome)
        if outcome == "deleted":
            db.delete(job)


def _op_rerun(world: _World, rng: random.Random) -> None:
    """Chạy lại job đã xong từ tts bằng giọng khác (có thể tốn credit theo extra_version)."""
    with session_scope() as db:
        done = db.scalars(select(Job.id).where(Job.status == "completed")).all()
    if not done:
        return
    job_id = rng.choice(list(done))
    with session_scope() as db:
        job = db.get(Job, job_id)
        assert job is not None
        job.run_no += 1
        job.status = "queued"
        quote = credits.quote(db, job, StageName.TTS, f"f5tts_vi_m{rng.choice([1, 2])}")
        try:
            created = credits.hold(db, user_id=job.owner_id, job=job, quote=quote)
        except ApiError:
            job.status = "failed"
            return
    if created is not None:
        world.open_jobs.append(job_id)


def _op_buy(world: _World, rng: random.Random) -> None:
    owner = rng.choice(world.users)
    with session_scope() as db:
        user = db.get(User, owner)
        assert user is not None
        order = billing.create_order(
            db,
            user,
            pack_id=rng.choice(["pack_2d4f6h8k", "pack_3p5r7t9v"]),
            method="bank_qr",
            request_key=uuid.uuid4().hex,
            provider=SimulatedProvider(),
        ).order
        outcome = rng.choice(["succeeded", "succeeded", "failed"])
        result = billing.confirm_order(db, order, outcome, provider=SimulatedProvider())
        if result.status == "succeeded":
            world.paid_orders.append(order.id)


def _op_refund(world: _World, rng: random.Random) -> None:
    if not world.paid_orders:
        return
    order_id = rng.choice(world.paid_orders)
    with session_scope() as db:
        admin = db.get(User, world.admin_id)
        assert admin is not None
        try:
            billing.refund(db, order_id, admin=admin, ip=None)
        except ApiError as error:
            if error.code != "ADJUSTMENT_EXCEEDS_BALANCE":
                raise


def _op_adjust(world: _World, rng: random.Random) -> None:
    owner = rng.choice(world.users)
    amount = rng.choice([-40, -5, 5, 25, 120])
    with session_scope() as db:
        try:
            credits.adjust(
                db,
                user_id=owner,
                admin_id=world.admin_id,
                amount=amount,
                reason="Điều chỉnh ngẫu nhiên khi kiểm thử",
                idempotency_key=uuid.uuid4().hex,
            )
        except ApiError as error:
            if error.code != "ADJUSTMENT_EXCEEDS_BALANCE":
                raise


def _op_toggle_pricing(world: _World, rng: random.Random) -> None:
    with session_scope() as db:
        admin = db.get(User, world.admin_id)
        assert admin is not None
        current = billing.pricing_settings(db)
        body = PricingSettingsUpdate(
            **{
                **current.model_dump(exclude={"updated_at"}),
                "credits_per_minute": rng.choice([1, 2]),
                "extra_version": rng.choice(["same_as_new", "half_price", "free"]),
                "rerun_edited": rng.choice(["free", "full_price"]),
                "auto_refund_failed": rng.random() < 0.7,
                "auto_refund_cancelled": rng.random() < 0.7,
            }
        )
        billing.save_pricing_settings(db, body, admin=admin, ip=None)


_OPERATIONS: list[Callable[[_World, random.Random], None]] = [
    _op_new_job,
    _op_new_job,
    _op_finish_job,
    _op_finish_job,
    _op_rerun,
    _op_buy,
    _op_refund,
    _op_adjust,
    _op_toggle_pricing,
]


@pytest.mark.parametrize("seed", [7, 2026])
def test_random_operations_reconcile(
    seed: int,
    make_user: Factory,
    make_admin: Factory,
    make_job: Factory,
    redis_client: Any,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("ORDERS_USER_PER_HOUR", "1000")
    get_settings.cache_clear()
    seed_packs()
    rng = random.Random(seed)
    users = [make_user().id for _ in range(3)]
    admin = make_admin()
    for user_id in users:
        with session_scope() as db:
            credits.grant_signup(db, user_id)
    world = _World(users, admin.id, make_job)
    for _ in range(90):
        rng.choice(_OPERATIONS)(world, rng)
    with session_scope() as db:
        assert reconcile.check(db) == []
        for user_id in users:
            user = db.get(User, user_id)
            assert user is not None and user.balance >= 0
    for user_id in users:
        assert balance_of(user_id) == ledger_sum(user_id)
    # Khi mọi job kết thúc, không còn khoản giữ nào.
    while world.open_jobs:
        _op_finish_job(world, rng)
    with session_scope() as db:
        assert db.scalar(select(CreditHold.id).where(CreditHold.status == "held")) is None
    assert reconcile_cli.main(["--check"]) == 0
    assert "sổ credit khớp" in capsys.readouterr().out


# ---- Đối soát tìm và sửa sai lệch ----
def test_reconcile_detects_and_fixes(
    make_user: Factory, make_job: Factory, owner_engine: Engine, capsys: pytest.CaptureFixture[str]
) -> None:
    drifted = make_user()
    fund(drifted.id, 20)
    stale_owner = make_user()
    fund(stale_owner.id, 10)
    finished = make_job(stale_owner, status="running")
    hold_job(finished)
    set_job(finished, status="failed")  # job đã failed mà khoản giữ vẫn held
    gone_owner = make_user()
    fund(gone_owner.id, 10)
    gone = make_job(gone_owner)
    hold_job(gone)
    with session_scope() as db:
        job = db.get(Job, gone)
        assert job is not None
        db.delete(job)  # job bị xoá mà chưa hoàn
    with owner_engine.begin() as connection:
        connection.execute(text("UPDATE users SET balance = balance + 7 WHERE id = :id"), {"id": drifted.id})

    with session_scope() as db:
        kinds = sorted((problem.kind, problem.subject) for problem in reconcile.check(db))
    assert ("balance_mismatch", drifted.id) in kinds
    assert ("balance_after_mismatch", drifted.id) in kinds
    assert sum(1 for kind, _ in kinds if kind == "stale_hold") == 2

    assert reconcile_cli.main(["--check"]) == 1
    out = capsys.readouterr().out
    assert "[balance_mismatch]" in out and "[stale_hold]" in out

    assert reconcile_cli.main(["--fix"]) == 0
    out = capsys.readouterr().out
    assert "Đã sửa [stale_hold]" in out and "sổ credit khớp" in out
    assert balance_of(drifted.id) == 20
    assert balance_of(stale_owner.id) == 10  # failed, tự hoàn đang bật
    assert balance_of(gone_owner.id) == 10  # mất job thì hoàn
    with session_scope() as db:
        reasons = {hold.job_id: hold.settled_reason for hold in db.scalars(select(CreditHold))}
    assert reasons == {finished: "failed", gone: "deleted"}
    assert reconcile_cli.main(["--check"]) == 0


def test_reconcile_restores_missing_release(
    make_user: Factory, make_job: Factory, owner_engine: Engine
) -> None:
    owner = make_user()
    fund(owner.id, 10)
    job_id = make_job(owner)
    hold_id = hold_job(job_id)
    with owner_engine.begin() as connection:
        connection.execute(
            text("UPDATE credit_holds SET status = 'released', settled_reason = 'failed' WHERE id = :id"),
            {"id": hold_id},
        )
    with session_scope() as db:
        assert [(p.kind, p.subject) for p in reconcile.check(db)] == [("settle_entry_missing", hold_id)]
        report = reconcile.fix(db)
        assert report.ok and [p.kind for p in report.fixed] == ["settle_entry_missing"]
    assert balance_of(owner.id) == 10 == ledger_sum(owner.id)


def test_reconcile_reports_unfixable(make_user: Factory, owner_engine: Engine) -> None:
    seed_packs()
    owner = make_user()
    with session_scope() as db:
        user = db.get(User, owner.id)
        assert user is not None
        order_id = billing.create_order(
            db, user, pack_id="pack_2d4f6h8k", method="card", request_key=None, provider=SimulatedProvider()
        ).order.id
    with owner_engine.begin() as connection:
        connection.execute(text("UPDATE orders SET status = 'succeeded' WHERE id = :id"), {"id": order_id})
    with session_scope() as db:
        report = reconcile.fix(db)
        assert [(p.kind, p.fixable) for p in report.problems] == [("order_entry_missing", False)]
    assert reconcile_cli.main(["--fix"]) == 1
