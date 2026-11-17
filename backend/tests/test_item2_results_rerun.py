"""第 2 项（看结果 / 失败重跑）的回归测试。

PostgreSQL 专属测试：BacktestJob.k_values 是 ARRAY、Draw.source_payload 是
JSONB、采集落库用 ON CONFLICT，SQLite 下跑不起来；DATABASE_URL 不是
Postgres 时整模块跳过（CI 的 backend job 自带 Postgres 服务，见
.github/workflows/ci.yml；本地跑：DATABASE_URL 指向一个空的测试库，
例如 postgresql+psycopg://lottery:<pw>@127.0.0.1:5432/lottery_quant_test）。

不发任何真实请求：采集重跑用桩掉的 SportteryClient（官方接口在测试环境
不可达是已知事实）；重跑测试断言的是“重新执行过”（错误被刷新、时间戳
被刷新），而不是“采集成功”。
"""

import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.api.deps import get_db
from app.core.enums import Game, ModelName, RunStatus
from app.db.base import Base
from app.db.session import SessionLocal, engine
from app.main import app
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
from app.services.collector import (
    claim_next_collector_job,
    process_collector_job,
)

pytestmark = pytest.mark.skipif(
    engine.dialect.name == "sqlite",
    reason="PostgreSQL-only: ARRAY/JSONB and ON CONFLICT paths",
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
    # 表由 alembic/测试库拥有，不在这里 drop，只清数据。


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
def client(session, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("app.core.config.settings.admin_api_key", ADMIN_KEY)

    def _override_get_db():
        yield session

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.pop(get_db, None)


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


def _seed_backtest_job(session, *, status: str = "succeeded") -> BacktestJob:
    job = BacktestJob(
        game="p5",
        model_name=ModelName.UNIFORM.value,
        parameters={},
        min_train_size=30,
        k_values=[1, 3],
        max_targets=None,
        status=status,
        progress_current=5,
        progress_total=5,
        summary={"evaluated_targets": 5},
    )
    session.add(job)
    session.commit()
    session.refresh(job)
    return job


def _seed_backtest_results(session, job: BacktestJob, count: int = 5) -> None:
    rows = []
    for index in range(1, count + 1):
        rows.append(
            BacktestResult(
                job_id=job.id,
                target_issue=f"26{index:03d}",
                target_date=date(2026, 1, 1) + timedelta(days=index),
                market="head_tail",
                mask="HT",
                k=1,
                hit=index % 2 == 0,
                actual_candidate="1234",
                actual_rank=index,
                baseline_probability=0.01,
                selected_probability_mass=0.02,
            )
        )
    session.add_all(rows)
    session.commit()


def _seed_collector_run(session, *, status: str, **overrides) -> CollectorRun:
    now = datetime.now(timezone.utc)
    run = CollectorRun(
        game="p5",
        mode="recent",
        status=status,
        requested_pages=1,
        pages_fetched=overrides.pop("pages_fetched", 0),
        rows_received=overrides.pop("rows_received", 0),
        rows_inserted=overrides.pop("rows_inserted", 0),
        rows_updated=overrides.pop("rows_updated", 0),
        started_at=overrides.pop("started_at", now - timedelta(hours=1)),
        finished_at=overrides.pop("finished_at", now - timedelta(minutes=30)),
        error_message=overrides.pop("error_message", None),
    )
    session.add(run)
    session.commit()
    session.refresh(run)
    return run


# --- 回测逐期明细 ---


def test_backtest_results_pagination_and_404(client, session) -> None:
    job = _seed_backtest_job(session)
    _seed_backtest_results(session, job, count=5)

    first = client.get(f"/api/v1/backtests/{job.id}/results", params={"limit": 2})
    assert first.status_code == 200
    body = first.json()
    assert body["total"] == 5
    assert body["limit"] == 2
    assert body["offset"] == 0
    assert [item["target_issue"] for item in body["items"]] == ["26001", "26002"]
    assert body["items"][0]["job_id"] == str(job.id)
    assert body["items"][0]["mask"] == "HT"
    assert body["items"][0]["actual_rank"] == 1

    last = client.get(
        f"/api/v1/backtests/{job.id}/results", params={"limit": 2, "offset": 4}
    )
    assert last.status_code == 200
    assert len(last.json()["items"]) == 1
    assert last.json()["items"][0]["target_issue"] == "26005"

    missing = client.get(f"/api/v1/backtests/{uuid.uuid4()}/results")
    assert missing.status_code == 404


def test_backtest_results_limit_is_capped(client, session) -> None:
    job = _seed_backtest_job(session)
    response = client.get(f"/api/v1/backtests/{job.id}/results", params={"limit": 999})
    assert response.status_code == 422


def test_backtest_list_supports_offset(client, session) -> None:
    for _ in range(3):
        _seed_backtest_job(session)
    page = client.get("/api/v1/backtests", params={"limit": 2, "offset": 2})
    assert page.status_code == 200
    assert len(page.json()) == 1
    default = client.get("/api/v1/backtests")
    assert default.status_code == 200
    assert len(default.json()) == 3


# --- 回放复查 ---


def test_replay_run_roundtrip(client, session) -> None:
    _seed_draws(session, count=40)
    created = client.post(
        "/api/v1/research/replay",
        json={
            "game": "p5",
            "target_issue": "26040",
            "model_name": "uniform",
            "parameters": {},
            "min_train_size": 30,
            "k_values": [1, 3, 6, 9, 18, 36, 72],
        },
        headers=HEADERS,
    )
    assert created.status_code == 200, created.text
    original = created.json()
    run_id = original["run_id"]

    fetched = client.get(f"/api/v1/research/runs/{run_id}")
    assert fetched.status_code == 200, fetched.text
    body = fetched.json()
    assert body["run_id"] == run_id
    assert body["target_issue"] == "26040"
    assert body["actual_four"] == original["actual_four"]
    assert body["data_hash_verified"] is True
    assert len(body["markets"]) == len(original["markets"])
    for original_market, fetched_market in zip(original["markets"], body["markets"]):
        assert fetched_market["mask"] == original_market["mask"]
        assert fetched_market["actual_rank"] == original_market["actual_rank"]
        assert fetched_market["actual_candidate"] == original_market["actual_candidate"]
        assert len(fetched_market["ranking"]) == len(original_market["ranking"])
        assert fetched_market["hit_by_k"] == original_market["hit_by_k"]

    history = client.get("/api/v1/research/runs")
    assert history.status_code == 200
    assert [item["id"] for item in history.json()] == [run_id]
    assert history.json()[0]["target_issue"] == "26040"
    assert history.json()[0]["train_size"] == 39

    missing = client.get(f"/api/v1/research/runs/{uuid.uuid4()}")
    assert missing.status_code == 404


def test_replay_run_warns_when_training_data_changed(client, session) -> None:
    _seed_draws(session, count=40)
    created = client.post(
        "/api/v1/research/replay",
        json={
            "game": "p5",
            "target_issue": "26040",
            "model_name": "uniform",
            "parameters": {},
            "min_train_size": 30,
            "k_values": [1, 3, 6, 9, 18, 36, 72],
        },
        headers=HEADERS,
    )
    run_id = created.json()["run_id"]

    from sqlalchemy import select

    first_draw = session.scalar(select(Draw).where(Draw.issue == "26001"))
    assert first_draw is not None
    first_draw.p1 = (first_draw.p1 + 1) % 10
    session.commit()

    fetched = client.get(f"/api/v1/research/runs/{run_id}")
    assert fetched.status_code == 200
    assert fetched.json()["data_hash_verified"] is False
    assert "发生变化" in fetched.json()["warning"]


# --- 采集失败重跑 ---


def test_collector_failed_run_now_retries_and_refreshes_error(
    client, session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "app.services.collector.SportteryClient", _FailingClient
    )
    old_started = datetime.now(timezone.utc) - timedelta(hours=1)
    run = _seed_collector_run(
        session,
        status=RunStatus.FAILED.value,
        error_message="old error from yesterday",
        pages_fetched=2,
        rows_received=7,
        started_at=old_started,
    )

    retried = process_collector_job(session, run.id)
    assert retried.status == RunStatus.FAILED.value
    assert "old error" not in (retried.error_message or "")
    assert "boom: official endpoint down" in (retried.error_message or "")
    assert retried.started_at is not None and retried.started_at > old_started
    assert retried.pages_fetched == 0
    assert retried.rows_received == 0
    assert retried.finished_at is not None

    # 走路由再重跑一次：仍会重新执行，而不是原样返回旧失败记录。
    via_route = client.post(
        f"/api/v1/collectors/runs/{run.id}/run-now", headers=HEADERS
    )
    assert via_route.status_code == 200
    assert via_route.json()["status"] == "failed"
    assert "boom: official endpoint down" in (via_route.json()["error_message"] or "")


def test_collector_running_run_now_does_not_rerun(
    session, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _must_not_run(*args: object, **kwargs: object) -> None:
        raise AssertionError("RUNNING job must not be re-executed")

    monkeypatch.setattr(
        "app.services.collector.SportteryClient", _FailingClient
    )
    run = _seed_collector_run(
        session,
        status=RunStatus.RUNNING.value,
        error_message=None,
        # 第 3 项起 RUNNING 有了超时回收：started_at 须是“新鲜”的（阈值内），
        # 否则会被视为僵尸先回收再重跑；本用例测的是新鲜 RUNNING 不抢跑。
        started_at=datetime.now(timezone.utc) - timedelta(minutes=10),
    )
    returned = process_collector_job(session, run.id)
    assert returned.status == RunStatus.RUNNING.value
    assert returned.error_message is None
    assert returned.id == run.id


def test_collector_succeeded_run_now_does_not_rerun(
    session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "app.services.collector.SportteryClient", _FailingClient
    )
    run = _seed_collector_run(
        session,
        status=RunStatus.SUCCEEDED.value,
        pages_fetched=3,
        rows_received=100,
        error_message=None,
    )
    returned = process_collector_job(session, run.id)
    assert returned.status == RunStatus.SUCCEEDED.value
    assert returned.pages_fetched == 3
    assert returned.rows_received == 100


def test_collector_worker_claim_path_still_executes(
    session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "app.services.collector.SportteryClient", _FailingClient
    )
    run = _seed_collector_run(session, status=RunStatus.QUEUED.value)
    claimed = claim_next_collector_job(session)
    assert claimed == run.id
    executed = process_collector_job(session, claimed, allow_running=True)
    assert executed.status == RunStatus.FAILED.value
    assert "boom: official endpoint down" in (executed.error_message or "")


def test_collector_runs_list_supports_offset(client, session) -> None:
    for _ in range(3):
        _seed_collector_run(session, status=RunStatus.SUCCEEDED.value)
    page = client.get("/api/v1/collectors/runs", params={"limit": 2, "offset": 2})
    assert page.status_code == 200
    assert len(page.json()) == 1
