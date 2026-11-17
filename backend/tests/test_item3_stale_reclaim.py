"""第 3 项（Worker 僵尸回收 + 回测 run-now RUNNING 保护）的回归测试。

PostgreSQL 专属测试：ARRAY/JSONB、FOR UPDATE SKIP LOCKED 在 SQLite 下
跑不起来；DATABASE_URL 不是 Postgres 时整模块跳过（与第 2 项测试同款
做法；本地跑：DATABASE_URL 指向一个空的测试库，例如
postgresql+psycopg://lottery:<pw>@127.0.0.1:5432/lottery_quant_test）。

不发任何真实请求：采集重跑用桩掉的 SportteryClient；回测重跑用 40 期
合成数据（与第 2 项测试同一做法）。阈值在测试里用 monkeypatch 缩短
（默认采集 3600 秒、回测 14400 秒），只为验证判断逻辑，不改默认值。
"""

from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.api.deps import get_db
from app.main import app

from app.core.enums import Game, ModelName, RunStatus
from app.db.base import Base
from app.db.session import SessionLocal, engine
from app.models import (
    BacktestJob,
    BacktestResult,
    CollectorRun,
    Draw,
    ModelRun,
    RankingEntry,
    SourceHealth,
    SourceSnapshot,
)
from app.services.backtest import (
    claim_next_backtest_job,
    process_backtest_job,
)
from app.services.collector import (
    claim_next_collector_job,
    process_collector_job,
)
from app.services.stale_jobs import (
    reclaim_stale_job_if_needed,
    reclaim_stale_running_jobs,
)

pytestmark = pytest.mark.skipif(
    engine.dialect.name == "sqlite",
    reason="PostgreSQL-only: ARRAY/JSONB and FOR UPDATE SKIP LOCKED paths",
)

ADMIN_KEY = "test-admin-key"
HEADERS = {"X-Admin-Key": ADMIN_KEY}


class _FailingClient:
    """SportteryClient 的桩：任何 fetch_page 都立刻失败（不重试、不发请求）。"""

    def __enter__(self) -> "_FailingClient":
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def fetch_page(self, game: Game, candidate: object, page_no: int) -> None:
        raise RuntimeError("boom: official endpoint down")


@pytest.fixture(scope="module", autouse=True)
def _create_tables() -> None:
    Base.metadata.create_all(bind=engine)
    yield


@pytest.fixture()
def session():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(autouse=True)
def _pin_collector_sources(monkeypatch: pytest.MonkeyPatch) -> None:
    """第 4 项起 process_collector_job 默认会轮询第三方源；旧测试钉死
    只用官方源（配合桩掉的 SportteryClient），不发任何真实请求。"""
    monkeypatch.setattr(
        "app.core.config.settings.collector_sources", "sporttery"
    )


@pytest.fixture(autouse=True)
def _clean(session) -> None:
    # 健康表也要清：失败计数不清零，单个测试内多次跑失败任务会
    # 把 sporttery 打进冷却，build_source_chain 就会跳过它。
    for model in (
        SourceHealth,
    ):
        session.execute(delete(model))
    session.commit()
    yield
    for model in (
        RankingEntry,
        BacktestResult,
        ModelRun,
        BacktestJob,
        CollectorRun,
        Draw,
        SourceHealth,
        SourceSnapshot,
    ):
        session.execute(delete(model))
    session.commit()


@pytest.fixture()
def _short_timeouts(monkeypatch: pytest.MonkeyPatch):
    """把僵尸阈值缩到 120 秒，便于用 started_at 前后 1 分钟构造边界。"""
    monkeypatch.setattr(
        "app.core.config.settings.collector_stale_running_timeout_seconds", 120
    )
    monkeypatch.setattr(
        "app.core.config.settings.backtest_stale_running_timeout_seconds", 120
    )
    # stale_jobs 在导入时取的是 settings 对象本身，改属性即生效；
    # 但它是从 app.core.config import settings，与此处同一对象。


def _seed_draws(session, count: int = 40, game: str = "p5") -> list[Draw]:
    rows = []
    for index in range(1, count + 1):
        digits = (index % 10, (index + 1) % 10, (index + 2) % 10, (index + 3) % 10)
        rows.append(
            Draw(
                game=game,
                issue=f"26{index:03d}",
                draw_date=date(2026, 1, 1) + timedelta(days=index),
                full_result=" ".join(str(d) for d in (*digits, 5)),
                p1=digits[0],
                p2=digits[1],
                p3=digits[2],
                p4=digits[3],
                rule_version="p5-current",
                source_url="https://example.invalid/test",
                source_hash=f"hash-{index}",
                source_payload={"lotteryDrawNum": f"26{index:03d}"},
                verified=False,
            )
        )
    session.add_all(rows)
    session.commit()
    return rows


def _seed_collector_run(
    session, *, status: str, started_ago: timedelta | None = None, **overrides
) -> CollectorRun:
    now = datetime.now(timezone.utc)
    run = CollectorRun(
        game="p5",
        mode="recent",
        status=status,
        requested_pages=1,
        started_at=(
            now - started_ago if started_ago is not None else now - timedelta(hours=1)
        ),
        finished_at=overrides.pop("finished_at", None),
        error_message=overrides.pop("error_message", None),
    )
    session.add(run)
    session.commit()
    session.refresh(run)
    return run


def _seed_backtest_job(
    session, *, status: str, started_ago: timedelta | None = None, **overrides
) -> BacktestJob:
    now = datetime.now(timezone.utc)
    job = BacktestJob(
        game="p5",
        model_name=ModelName.UNIFORM.value,
        parameters={},
        min_train_size=30,
        k_values=[1, 3],
        max_targets=None,
        status=status,
        progress_current=overrides.pop("progress_current", 0),
        progress_total=overrides.pop("progress_total", 0),
        started_at=(
            now - started_ago if started_ago is not None else now - timedelta(hours=1)
        ),
        finished_at=overrides.pop("finished_at", None),
        error_message=overrides.pop("error_message", None),
    )
    session.add(job)
    session.commit()
    session.refresh(job)
    return job


@pytest.fixture()
def client(session, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("app.core.config.settings.admin_api_key", ADMIN_KEY)

    def _override_get_db():
        yield session

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.pop(get_db, None)


# --- 批量回收 ---


def test_reclaim_stale_collector_and_backtest(session, _short_timeouts) -> None:
    stale_collector = _seed_collector_run(
        session, status=RunStatus.RUNNING.value, started_ago=timedelta(minutes=5)
    )
    stale_backtest = _seed_backtest_job(
        session, status=RunStatus.RUNNING.value, started_ago=timedelta(minutes=5)
    )

    counts = reclaim_stale_running_jobs(session)
    assert counts == {"collector": 1, "backtest": 1}

    collector = session.get(CollectorRun, stale_collector.id)
    assert collector.status == RunStatus.FAILED.value
    assert "Worker 超时未完成，已回收为可重跑" in (collector.error_message or "")
    assert collector.finished_at is not None

    backtest = session.get(BacktestJob, stale_backtest.id)
    assert backtest.status == RunStatus.FAILED.value
    assert "Worker 超时未完成，已回收为可重跑" in (backtest.error_message or "")


def test_reclaim_leaves_fresh_running_alone(session, _short_timeouts) -> None:
    fresh = _seed_collector_run(
        session, status=RunStatus.RUNNING.value, started_ago=timedelta(seconds=60)
    )
    queued = _seed_collector_run(
        session, status=RunStatus.QUEUED.value, started_ago=timedelta(hours=2)
    )
    succeeded = _seed_collector_run(
        session, status=RunStatus.SUCCEEDED.value, started_ago=timedelta(hours=2)
    )

    counts = reclaim_stale_running_jobs(session)
    assert counts == {"collector": 0, "backtest": 0}
    assert session.get(CollectorRun, fresh.id).status == RunStatus.RUNNING.value
    assert session.get(CollectorRun, queued.id).status == RunStatus.QUEUED.value
    assert session.get(CollectorRun, succeeded.id).status == RunStatus.SUCCEEDED.value


def test_reclaim_is_idempotent(session, _short_timeouts) -> None:
    _seed_collector_run(
        session, status=RunStatus.RUNNING.value, started_ago=timedelta(minutes=5)
    )
    assert reclaim_stale_running_jobs(session)["collector"] == 1
    # 第二次：已被回收为 FAILED，不再计数、不再改写。
    assert reclaim_stale_running_jobs(session) == {"collector": 0, "backtest": 0}


def test_reclaim_skips_row_locked_by_another_session(session, _short_timeouts) -> None:
    """并发安全：另一会话正锁着该行时，回收 SKIP LOCKED 跳过、不阻塞、不回收。"""
    stale = _seed_collector_run(
        session, status=RunStatus.RUNNING.value, started_ago=timedelta(minutes=5)
    )
    other = SessionLocal()
    try:
        other.execute(
            select(CollectorRun)
            .where(CollectorRun.id == stale.id)
            .with_for_update()
        )
        # other 持有行锁且未提交：本次回收必须跳过它（而不是卡住等锁）。
        counts = reclaim_stale_running_jobs(session)
        assert counts == {"collector": 0, "backtest": 0}
        assert session.get(CollectorRun, stale.id).status == RunStatus.RUNNING.value
    finally:
        other.rollback()
        other.close()
    # 锁释放后再次回收：正常回收。
    assert reclaim_stale_running_jobs(session)["collector"] == 1


def test_reclaim_stale_job_if_needed_single_row(session, _short_timeouts) -> None:
    stale = _seed_collector_run(
        session, status=RunStatus.RUNNING.value, started_ago=timedelta(minutes=5)
    )
    assert reclaim_stale_job_if_needed(session, stale, kind="collector") is True
    session.commit()
    assert session.get(CollectorRun, stale.id).status == RunStatus.FAILED.value

    fresh = _seed_collector_run(
        session, status=RunStatus.RUNNING.value, started_ago=timedelta(seconds=30)
    )
    assert reclaim_stale_job_if_needed(session, fresh, kind="collector") is False
    session.rollback()
    assert session.get(CollectorRun, fresh.id).status == RunStatus.RUNNING.value


# --- 回收后可重跑（run-now 语义） ---


def test_stale_collector_run_now_recovers_and_reruns(
    session, monkeypatch: pytest.MonkeyPatch, _short_timeouts
) -> None:
    monkeypatch.setattr("app.services.collector.SportteryClient", _FailingClient)
    stale = _seed_collector_run(
        session, status=RunStatus.RUNNING.value, started_ago=timedelta(minutes=5)
    )
    # 不带 allow_running 的 run-now：僵尸先被回收再重跑，而不是原样返回。
    rerun = process_collector_job(session, stale.id)
    assert rerun.status == RunStatus.FAILED.value
    assert "boom: official endpoint down" in (rerun.error_message or "")
    assert "Worker 超时未完成" not in (rerun.error_message or "")


def test_stale_backtest_run_now_recovers_and_succeeds(
    session, _short_timeouts
) -> None:
    _seed_draws(session, count=40)
    stale = _seed_backtest_job(
        session, status=RunStatus.RUNNING.value, started_ago=timedelta(minutes=5)
    )
    rerun = process_backtest_job(session, stale.id)
    assert rerun.status == RunStatus.SUCCEEDED.value
    assert rerun.summary is not None
    assert rerun.summary["evaluated_targets"] == 10
    assert rerun.error_message is None


# --- 回测 RUNNING 保护（对齐采集侧） ---


def test_backtest_running_run_now_does_not_rerun(session, _short_timeouts) -> None:
    job = _seed_backtest_job(
        session,
        status=RunStatus.RUNNING.value,
        started_ago=timedelta(seconds=30),
        progress_current=7,
        progress_total=10,
    )
    session.add(
        BacktestResult(
            job_id=job.id,
            target_issue="26001",
            target_date=date(2026, 1, 1),
            market="head_tail",
            mask="HT",
            k=1,
            hit=True,
            actual_candidate="1234",
            actual_rank=1,
            baseline_probability=0.01,
            selected_probability_mass=0.02,
        )
    )
    session.commit()

    returned = process_backtest_job(session, job.id)
    assert returned.status == RunStatus.RUNNING.value
    assert returned.progress_current == 7
    # 旧结果未被删（重入执行会先删旧结果），证明没有重跑。
    remaining = session.scalar(
        select(BacktestResult).where(BacktestResult.job_id == job.id)
    )
    assert remaining is not None


def test_backtest_worker_claim_path_still_executes(session, _short_timeouts) -> None:
    _seed_draws(session, count=40)
    job = _seed_backtest_job(session, status=RunStatus.QUEUED.value)
    claimed = claim_next_backtest_job(session)
    assert claimed == job.id
    executed = process_backtest_job(session, claimed, allow_running=True)
    assert executed.status == RunStatus.SUCCEEDED.value


def test_backtest_failed_run_now_still_reruns(session, _short_timeouts) -> None:
    """FAILED 重跑语义不变（第 2 项原有行为）：删旧结果后重算成功。"""
    _seed_draws(session, count=40)
    job = _seed_backtest_job(
        session,
        status=RunStatus.FAILED.value,
        error_message="old failure",
    )
    session.add(
        BacktestResult(
            job_id=job.id,
            target_issue="26001",
            target_date=date(2026, 1, 1),
            market="head_tail",
            mask="HT",
            k=1,
            hit=True,
            actual_candidate="1234",
            actual_rank=1,
            baseline_probability=0.01,
            selected_probability_mass=0.02,
        )
    )
    session.commit()
    rerun = process_backtest_job(session, job.id)
    assert rerun.status == RunStatus.SUCCEEDED.value
    assert rerun.error_message is None


def test_collector_claim_path_unaffected_by_reclaim(session, _short_timeouts) -> None:
    """claim 仍只捞 QUEUED：僵尸 RUNNING 不会被认领，只能先回收再重跑。"""
    _seed_collector_run(
        session, status=RunStatus.RUNNING.value, started_ago=timedelta(minutes=5)
    )
    assert claim_next_collector_job(session) is None
    reclaim_stale_running_jobs(session)
    assert claim_next_collector_job(session) is None  # 已变 FAILED，不进队列


# --- 路由级：run-now 是用户实际点的入口 ---


def test_backtest_run_now_route_running_returns_as_is(
    client, session, _short_timeouts
) -> None:
    job = _seed_backtest_job(
        session,
        status=RunStatus.RUNNING.value,
        started_ago=timedelta(seconds=30),
    )
    response = client.post(f"/api/v1/backtests/{job.id}/run-now", headers=HEADERS)
    assert response.status_code == 200
    assert response.json()["status"] == "running"


def test_backtest_run_now_route_recovers_stale(
    client, session, _short_timeouts
) -> None:
    _seed_draws(session, count=40)
    job = _seed_backtest_job(
        session,
        status=RunStatus.RUNNING.value,
        started_ago=timedelta(minutes=5),
    )
    response = client.post(f"/api/v1/backtests/{job.id}/run-now", headers=HEADERS)
    assert response.status_code == 200
    assert response.json()["status"] == "succeeded"


def test_collector_run_now_route_recovers_stale(
    client, session, monkeypatch: pytest.MonkeyPatch, _short_timeouts
) -> None:
    monkeypatch.setattr("app.services.collector.SportteryClient", _FailingClient)
    run = _seed_collector_run(
        session, status=RunStatus.RUNNING.value, started_ago=timedelta(minutes=5)
    )
    response = client.post(
        f"/api/v1/collectors/runs/{run.id}/run-now", headers=HEADERS
    )
    assert response.status_code == 200
    body = response.json()
    # 僵尸先回收再重跑：桩客户端立刻失败，最终状态为 failed（带新错误），
    # 而不是原样返回旧 RUNNING 记录。
    assert body["status"] == "failed"
    assert "boom: official endpoint down" in (body["error_message"] or "")
