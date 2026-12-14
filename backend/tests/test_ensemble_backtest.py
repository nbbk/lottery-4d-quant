import os
import subprocess
import sys
from datetime import date, timedelta
from io import BytesIO
from pathlib import Path

import numpy as np
import pytest
from openpyxl import load_workbook
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from app.api.routes.backtests import create_backtest, export_backtest
from app.core.enums import DEFAULT_K_VALUES, Game, MarketMask, market_tiers
from app.db.base import Base
from app.models import BacktestJob, BacktestResult, Draw
from app.quant.markets import actual_rank, market_views
from app.quant.models import walk_forward_distributions
from app.quant.types import DrawVector
from app.schemas.common import BacktestCreate
from app.services.backtest import create_backtest_job, process_backtest_job
from app.services.probability_summary import ensemble_components, summarize_probability


@pytest.mark.parametrize("game", list(Game))
def test_ensemble_matches_each_historical_prefix_and_exports(game):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    rng = np.random.default_rng(123 if game == Game.P5 else 456)
    draws = [
        DrawVector(str(i), date(2024, 1, 1) + timedelta(days=i), tuple(map(int, digits)))
        for i, digits in enumerate(rng.integers(0, 10, (110, 4)))
    ]
    with Session(engine) as session:
        for draw in draws:
            a, b, c, d = draw.digits
            session.add(
                Draw(
                    issue=draw.issue,
                    draw_date=draw.draw_date,
                    game=game.value,
                    full_result=f"{a}{b}{c}{d}0",
                    p1=a,
                    p2=b,
                    p3=c,
                    p4=d,
                    source_hash=draw.issue,
                    source_url="test",
                )
            )
        payload = BacktestCreate(
            game=game, model_name="ensemble", min_train_size=100, max_targets=10
        )
        job = create_backtest(payload, session)
        assert job.model_name == "ensemble" and job.parameters == {}
        job = process_backtest_job(session, job.id)
        assert job.status == "succeeded", job.error_message
        assert len(job.summary["metrics"]) == 6 * len(DEFAULT_K_VALUES) + 4 + 4 * 3
        results = {
            (r.target_issue, r.mask, r.k): r for r in session.scalars(select(BacktestResult))
        }
        assert len(results) == 580
        for index, grid in enumerate(
            walk_forward_distributions("ensemble", draws, range(100, 110), {}), 100
        ):
            components = ensemble_components(tuple(draws[:index]))
            assert len(components) == 4
            expected = np.mean(list(components.values()), axis=0)
            np.testing.assert_array_equal(grid, expected)
            target = draws[index]
            for view in market_views(expected, target.digits):
                rank = actual_rank(view.values, view.actual_index)
                for k in market_tiers(view.mask):
                    row = results[target.issue, view.mask.value, k]
                    assert row.actual_rank == rank and row.hit == (rank <= k)
                    assert row.selected_probability_mass == pytest.approx(
                        np.sort(view.values)[-k:].sum()
                    )
        report = summarize_probability(session, game, "ensemble")
        assert report["audit"]["job_id"] == str(job.id)
        assert report["audit"]["targets"] == 10 and report["audit"]["k"] == 9
        for m in job.summary["metrics"]:
            windows = report["ensemble_history"][m["mask"]][m["k"]]
            assert windows[-1]["n"] == 10 and windows[-1]["hits"]["ensemble"] == m["hits"]
        xlsx = export_backtest(job.id, session, MarketMask.HT, MarketMask.HT, 9)
        book = load_workbook(BytesIO(xlsx.body), read_only=True)
        assert "综合四种模型" in book["回测结果"]["A1"].value
        assert book["回测结果"].max_row == 23
        book.close()
        xlsx = export_backtest(job.id, session, MarketMask.EXACT4, MarketMask.EXACT4, 1024)
        book = load_workbook(BytesIO(xlsx.body), read_only=True)
        assert book["回测结果"].max_row == 27
        assert book["回测结果"]["A15"].value == 1024
        assert book["回测结果"]["C15"].value == pytest.approx(0.1024)
        assert book["命中率排名"].max_row == 61
        book.close()
        xlsx = export_backtest(job.id, session, MarketMask.T234, MarketMask.T234, 512)
        book = load_workbook(BytesIO(xlsx.body), read_only=True)
        assert book["回测结果"]["A14"].value == 512
        assert book["回测结果"]["C14"].value == pytest.approx(0.512)
        assert book["回测结果"].max_row == 26
        book.close()


@pytest.mark.parametrize(("size", "params"), [(99, {}), (100, {"alpha": 2})])
def test_ensemble_requires_minimum_and_fixed_parameters(size, params):
    with (
        Session(create_engine("sqlite://")) as session,
        pytest.raises(ValueError, match="综合四种模型"),
    ):
        create_backtest_job(
            session,
            game=Game.P5,
            model_name="ensemble",
            parameters=params,
            min_train_size=size,
            max_targets=10,
        )


def test_portable_migration_retains_previous_results(tmp_path):
    url = "sqlite+pysqlite:///" + (tmp_path / "portable.db").as_posix()

    def migrate(revision):
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", revision],
            cwd=Path(__file__).resolve().parents[1],
            env={**os.environ, "DATABASE_URL": url},
            check=True,
        )

    migrate("20261209_0003")
    engine = create_engine(url)
    with Session(engine) as db:
        old = BacktestJob(game="p5", model_name="uniform", k_values=[9], status="succeeded")
        db.add(old)
        db.flush()
        old_id = old.id
        db.add(
            BacktestResult(
                job_id=old_id,
                target_issue="00123",
                target_date=date(2025, 1, 1),
                market="head_tail",
                mask="HT",
                k=9,
                hit=True,
                actual_candidate="0XX0",
                actual_rank=1,
                baseline_probability=0.09,
                selected_probability_mass=0.09,
            )
        )
        db.commit()
    engine.dispose()
    migrate("head")
    with Session(engine) as db:
        assert not db.execute(text("PRAGMA foreign_key_check")).all()
        assert db.get(BacktestJob, old_id).results[0].target_issue == "00123"
        new = create_backtest_job(
            db,
            game=Game.P5,
            model_name="ensemble",
            parameters={},
            min_train_size=100,
            max_targets=10,
        )
        assert new.model_name == "ensemble"
    engine.dispose()
