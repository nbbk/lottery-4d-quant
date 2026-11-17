"""第 4 项（多源兜底采集）的回归测试（PostgreSQL 专属）。

DATABASE_URL 不是 Postgres 时整模块跳过（与第 2/3 项测试同款做法）。
兜底顺序、交叉核对 verified、配置开关、冷却降级、健康接口、CLI 导出。
采集执行用桩掉的适配器（不发真实请求）；各源解析器的纯单测在
test_collector_parser.py 里（录制的真实返回样例）；真实源的连通性
由本地实测覆盖（见多源兜底实施记录），不在 pytest 里跑。
"""

import json
from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.api.deps import get_db
from app.core.enums import Game, RunStatus
from app.db.base import Base
from app.db.session import SessionLocal, engine
from app.main import app
from app.models import CollectorRun, Draw, SourceHealth, SourceSnapshot
from app.services.collector import (
    build_source_chain,
    crosscheck_draws,
    fetch_page_with_fallback,
    process_collector_job,
    verify_unverified_history,
)
from app.services.sources import (
    THIRD_PARTY_ADAPTER_CLASSES,
    BaseSourceAdapter,
    FetchedPage,
    ParsedDraw,
    _make_draw,
    record_source_attempt,
)

pytestmark = pytest.mark.skipif(
    engine.dialect.name == "sqlite",
    reason="PostgreSQL-only: ARRAY/JSONB and ON CONFLICT paths",
)

ADMIN_KEY = "test-admin-key"
HEADERS = {"X-Admin-Key": ADMIN_KEY}

# ---------------------------------------------------------------------------
# PG 测试：fixtures
# ---------------------------------------------------------------------------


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
def _clean(session) -> None:
    for model in (SourceHealth,):
        session.execute(delete(model))
    session.commit()
    yield
    for model in (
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
    app.dependency_overrides.clear()


def _draw(game: Game, issue: str, numbers: str, day: str = "2026-11-16") -> ParsedDraw:
    return _make_draw(
        game,
        issue,
        datetime.strptime(day, "%Y-%m-%d").date(),
        [int(x) for x in numbers.split()],
        f"https://stub.invalid/{game.value}",
        {"stub": True},
    )


class _StubAdapter(BaseSourceAdapter):
    """桩适配器：不发请求；fetch_page 第 1 页返回固定数据，其余页为空。"""

    def __init__(
        self,
        name: str,
        group: str,
        draws: tuple[ParsedDraw, ...] = (),
        *,
        fail: bool = False,
        issues: tuple[ParsedDraw, ...] | None = None,
        bulk_lookup: bool = False,
        single_lookup: bool = False,
    ) -> None:
        self.name = name
        self.group = group
        self._draws = draws
        self._fail = fail
        self._issues = issues if issues is not None else draws
        self.bulk_lookup = bulk_lookup
        self.single_lookup = single_lookup

    def fetch_page(self, game: Game, page_no: int, http):  # type: ignore[no-untyped-def]
        if self._fail:
            raise RuntimeError(f"{self.name} down")
        if page_no > 1:
            return FetchedPage(game, f"https://{self.name}.invalid", page_no, "h", 1, ())
        return FetchedPage(
            game, f"https://{self.name}.invalid", 1, "h", 1, tuple(self._draws)
        )

    def fetch_issues(self, game: Game, issues: set[str], http):  # type: ignore[no-untyped-def]
        if self._fail:
            raise RuntimeError(f"{self.name} down")
        return {d.issue: d for d in self._issues if d.issue in issues}


def _seed_draws(session, game: Game = Game.P5, *, verified: bool = False) -> list[Draw]:
    rows = []
    for index in range(3):
        row = Draw(
            game=game.value,
            issue=f"2630{4 + index}",
            draw_date=date(2026, 11, 14 + index),
            full_result=f"1 2 3 {index} 5",
            p1=1,
            p2=2,
            p3=3,
            p4=index,
            rule_version="p5-current",
            source_url="https://data.17500.cn/pl5_asc.txt",
            source_hash=f"seed-{index}",
            source_payload={"seed": index},
            verified=verified,
        )
        rows.append(row)
    session.add_all(rows)
    session.commit()
    return rows


def _seed_collector_run(session, game: Game = Game.P5) -> CollectorRun:
    run = CollectorRun(
        game=game.value,
        mode="recent",
        status=RunStatus.QUEUED.value,
        requested_pages=3,
    )
    session.add(run)
    session.commit()
    session.refresh(run)
    return run


# ---------------------------------------------------------------------------
# 兜底顺序
# ---------------------------------------------------------------------------


def test_fetch_page_falls_back_to_next_source(session) -> None:
    chain = [
        _StubAdapter("sporttery", "official", fail=True),
        _StubAdapter("17500", "17500", draws=(_draw(Game.P5, "26306", "0 3 2 4 3"),)),
    ]
    page, selected = fetch_page_with_fallback(session, chain, Game.P5, 1, None)  # type: ignore[arg-type]
    assert selected.name == "17500"
    assert [d.issue for d in page.draws] == ["26306"]


def test_fetch_page_all_sources_fail(session) -> None:
    chain = [
        _StubAdapter("sporttery", "official", fail=True),
        _StubAdapter("17500", "17500", fail=True),
    ]
    with pytest.raises(RuntimeError, match="All collector sources failed"):
        fetch_page_with_fallback(session, chain, Game.P5, 1, None)  # type: ignore[arg-type]


def test_process_job_uses_fallback_source(session, monkeypatch: pytest.MonkeyPatch) -> None:
    draws = (
        _draw(Game.P5, "26306", "0 3 2 4 3"),
        _draw(Game.P5, "26305", "2 6 0 8 1"),
    )
    chain = [
        _StubAdapter("sporttery", "official", fail=True),
        _StubAdapter(
            "17500", "17500", draws=draws, bulk_lookup=True,
        ),
        _StubAdapter("500com", "500com", draws=draws, bulk_lookup=True),
    ]
    monkeypatch.setattr(
        "app.services.collector.build_source_chain", lambda s: chain
    )
    run = _seed_collector_run(session)
    result = process_collector_job(session, run.id)
    assert result.status == RunStatus.SUCCEEDED.value
    stored = list(session.scalars(select(Draw)))
    assert sorted(d.issue for d in stored) == ["26305", "26306"]
    # _persist_page 落库用 ParsedDraw 自带的 source_url；桩的 _make_draw
    # 传的是 stub 地址，真实适配器传的是取数页面的 URL（可追溯到源）。
    assert all(d.source_url == "https://stub.invalid/p5" for d in stored)
    # 17500（主源）+ 500com（独立源）一致 → verified 被置 True。
    assert all(d.verified for d in stored)


# ---------------------------------------------------------------------------
# 交叉核对与 verified
# ---------------------------------------------------------------------------


def test_crosscheck_marks_verified_when_two_sources_agree(session) -> None:
    mine = [
        _draw(Game.P5, "26304", "1 2 3 0 5", "2026-11-14"),
        _draw(Game.P5, "26305", "1 2 3 1 5", "2026-11-15"),
    ]
    _seed_draws(session)
    chain = [
        _StubAdapter("17500", "17500", draws=tuple(mine), bulk_lookup=True),
        _StubAdapter("500com", "500com", draws=tuple(mine), bulk_lookup=True),
    ]
    summary = crosscheck_draws(
        session, Game.P5, mine, "17500", chain, None,  # type: ignore[arg-type]
        max_check=3, max_single_queries=10,
    )
    assert summary == {"checked": 2, "verified": 2, "mismatched": []}
    stored = list(session.scalars(select(Draw)))
    by_issue = {d.issue: d for d in stored}
    assert by_issue["26304"].verified is True
    assert by_issue["26305"].verified is True
    assert by_issue["26306"].verified is False  # 没被核对到的期不动


def test_crosscheck_mismatch_keeps_false_and_does_not_overwrite(session) -> None:
    mine = [_draw(Game.P5, "26306", "1 2 3 2 5", "2026-11-16")]
    _seed_draws(session)
    other = [_draw(Game.P5, "26306", "9 9 9 9 9")]
    chain = [
        _StubAdapter("17500", "17500", draws=tuple(mine), bulk_lookup=True),
        _StubAdapter("500com", "500com", draws=tuple(other), bulk_lookup=True),
    ]
    summary = crosscheck_draws(
        session, Game.P5, mine, "17500", chain, None,  # type: ignore[arg-type]
        max_check=3, max_single_queries=10,
    )
    assert summary["checked"] == 1
    assert summary["verified"] == 0
    assert len(summary["mismatched"]) == 1
    stored = list(session.scalars(select(Draw)))
    by_issue = {d.issue: d for d in stored}
    assert by_issue["26306"].verified is False
    assert by_issue["26306"].full_result == "1 2 3 2 5"  # 种子值没被覆盖


def test_crosscheck_same_upstream_does_not_count(session) -> None:
    mine = [_draw(Game.P5, "26306", "0 3 2 4 3")]
    _seed_draws(session)
    # qxtool 与官方同一上游（group 都是 official）：链上只有它能核对时，
    # checked 必须为 0，verified 不能被置 True。
    chain = [
        _StubAdapter("sporttery", "official", draws=tuple(mine)),
        _StubAdapter("qxtool", "official", draws=tuple(mine), single_lookup=True),
    ]
    summary = crosscheck_draws(
        session, Game.P5, mine, "sporttery", chain, None,  # type: ignore[arg-type]
        max_check=3, max_single_queries=10,
    )
    assert summary["checked"] == 0
    assert summary["verified"] == 0


def test_verify_unverified_history_backfills(session) -> None:
    _seed_draws(session)  # 3 期，verified=False，来源 17500
    chain = [
        _StubAdapter(
            "17500",
            "17500",
            draws=tuple(
                _draw(Game.P5, f"2630{4 + i}", f"1 2 3 {i} 5", f"2026-11-{14 + i}")
                for i in range(3)
            ),
            bulk_lookup=True,
        ),
        _StubAdapter(
            "500com",
            "500com",
            draws=tuple(
                _draw(Game.P5, f"2630{4 + i}", f"1 2 3 {i} 5", f"2026-11-{14 + i}")
                for i in range(3)
            ),
            bulk_lookup=True,
        ),
    ]
    summary = verify_unverified_history(session, Game.P5, chain, None)  # type: ignore[arg-type]
    assert summary["checked"] == 3
    assert summary["verified"] == 3
    stored = list(session.scalars(select(Draw)))
    assert all(d.verified for d in stored)


# ---------------------------------------------------------------------------
# 配置开关与冷却降级
# ---------------------------------------------------------------------------


def test_build_chain_skips_unknown_names_and_missing_keys(
    session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "app.core.config.settings.collector_sources",
        "sporttery,no-such-source,owlcloud,17500",
    )
    chain = build_source_chain(session)
    assert [a.name for a in chain] == ["sporttery", "17500"]


def test_build_chain_empty_raises(session, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.core.config.settings.collector_sources", "nope,owlcloud")
    with pytest.raises(ValueError, match="没有可用的采集源"):
        build_source_chain(session)


def test_cooldown_skips_source_then_recovers(session, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.core.config.settings.collector_sources", "sporttery,17500"
    )
    monkeypatch.setattr(
        "app.core.config.settings.collector_source_max_failures", 2
    )
    monkeypatch.setattr(
        "app.core.config.settings.collector_source_cooldown_hours", 24.0
    )
    record_source_attempt(session, "17500", ok=False, latency_ms=10, error="boom")
    assert [a.name for a in build_source_chain(session)] == ["sporttery", "17500"]
    record_source_attempt(session, "17500", ok=False, latency_ms=10, error="boom")
    # 连续失败满 2 次 → 冷却 24 小时，链里跳过 17500。
    assert [a.name for a in build_source_chain(session)] == ["sporttery"]
    # 冷却期过了 → 自动再试。
    row = session.get(SourceHealth, "17500")
    assert row is not None and row.cooldown_until is not None
    row.cooldown_until = datetime.now(UTC) - timedelta(seconds=1)
    session.commit()
    assert [a.name for a in build_source_chain(session)] == ["sporttery", "17500"]
    record_source_attempt(session, "17500", ok=True, latency_ms=5)
    row = session.get(SourceHealth, "17500")
    assert row is not None and row.consecutive_failures == 0
    assert row.cooldown_until is None


def test_registry_has_all_configured_sources() -> None:
    from app.core.config import settings
    from app.services.collector import SOURCE_REGISTRY

    assert set(settings.collector_sources_list) <= set(SOURCE_REGISTRY)
    assert set(THIRD_PARTY_ADAPTER_CLASSES) == {
        "17500", "500com", "qxtool", "owlcloud", "juhe", "liuliu1",
    }


# ---------------------------------------------------------------------------
# 健康接口与 CLI 导出
# ---------------------------------------------------------------------------


def test_sources_health_endpoint(client) -> None:
    response = client.get("/api/v1/collectors/sources")
    assert response.status_code == 200
    body = response.json()
    names = [item["name"] for item in body]
    assert names == [
        "sporttery", "17500", "500com", "qxtool", "owlcloud", "juhe", "liuliu1",
    ]
    by_name = {item["name"]: item for item in body}
    assert by_name["17500"]["enabled"] is True
    assert by_name["17500"]["needs_key"] is False
    assert by_name["owlcloud"]["enabled"] is False  # 无 Key
    assert by_name["owlcloud"]["has_key"] is False
    assert by_name["owlcloud"]["consecutive_failures"] == 0
    # 响应里绝不能出现 Key 本身。
    assert "da_live_" not in json.dumps(body)
    assert "SK-" not in json.dumps(body)


def test_cli_export_draws_writes_csv(session, tmp_path) -> None:
    from app.cli import cmd_export_draws

    _seed_draws(session)
    out = tmp_path / "draws.csv"
    args = type("Args", (), {"out": str(out), "game": "all"})()
    assert cmd_export_draws(args) == 0
    lines = out.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "game,issue,draw_date,full_result,verified,source_url"
    assert len(lines) == 4  # 表头 + 3 期
    assert lines[1].startswith("p5,26304,2026-11-14,1 2 3 0 5,0,")
