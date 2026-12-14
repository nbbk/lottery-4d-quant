from datetime import date, timedelta
from io import BytesIO
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.deps import get_db
from app.api.routes.backtests import router
from app.core.enums import DEFAULT_K_VALUES, MARKET_SPACE_SIZE, MarketMask
from app.db.base import Base
from app.models import BacktestJob, BacktestResult

N = 205
START = date(2025, 1, 1)


@pytest.fixture
def export():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    app = FastAPI()
    app.include_router(router)

    def session():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = session
    metrics = []
    for mask in MarketMask:
        for k in DEFAULT_K_VALUES:
            hits = {MarketMask.HT: 7, MarketMask.EXACT4: 1}.get(mask, 2)
            base = k / MARKET_SPACE_SIZE[mask]
            metrics.append(
                dict(
                    mask=mask.value,
                    k=k,
                    n=N,
                    hits=hits,
                    hit_rate=hits / N,
                    baseline_probability=base,
                    absolute_lift=hits / N - base,
                    relative_lift=hits / N / base,
                    wilson_low=0.01,
                    wilson_high=0.08,
                    p_value_one_sided=0.07,
                    significant_after_bonferroni=False,
                    max_miss_streak=20,
                    mean_actual_rank=42.5,
                )
            )
    uid = uuid4()
    with Session(engine) as db:
        db.add(
            BacktestJob(
                id=uid,
                game="p5",
                model_name="uniform",
                k_values=list(DEFAULT_K_VALUES),
                status="succeeded",
                summary=dict(
                    target_start=START.isoformat(),
                    target_end=(START + timedelta(days=N - 1)).isoformat(),
                    evaluated_targets=N,
                    metrics=metrics,
                ),
            )
        )
        db.flush()
        for i in range(N):
            db.add(
                BacktestResult(
                    job_id=uid,
                    mask="EXACT4",
                    market="exact4",
                    k=9,
                    target_issue=f"{i:05d}",
                    target_date=START + timedelta(days=i),
                    hit=i == 0,
                    actual_candidate="0023",
                    actual_rank=3 if not i else 72,
                    baseline_probability=0.0009,
                    selected_probability_mass=0.001,
                )
            )
        db.commit()
    with TestClient(app) as client:

        def get(job=uid, **overrides):
            params = {"summary_mask": "HT", "mask": "EXACT4", "k": 9, **overrides}
            return client.get(f"/backtests/{job}/export.xlsx", params=params)

        yield get, engine, uid
    engine.dispose()


def test_export_all_filtered_rows_and_ranking(export):
    get, _, _ = export
    response = get()
    assert response.status_code == 200
    assert "attachment" in response.headers["content-disposition"]
    assert "no-store" in response.headers["cache-control"]
    book = load_workbook(BytesIO(response.content), read_only=True)
    sheet = book["回测结果"]
    assert sheet.max_row == 13 + N
    assert [sheet[f"A{i}"].value for i in range(5, 12)] == list(DEFAULT_K_VALUES)
    assert sheet["B5"].value == pytest.approx(7 / N)
    assert sheet["B5"].number_format == "0.000%"
    assert sheet["F5"].value == "1.00% – 8.00%"
    assert "EXACT4" in sheet["A12"].value
    assert sheet["A14"].value == "00204"
    assert sheet["B14"].value.date() == START + timedelta(days=N - 1)
    assert sheet["E14"].value == "0023"
    assert sheet["F14"].value == 72
    assert sheet["H14"].value == 0.001
    assert sheet[f"D{13 + N}"].value == "命中"
    ranking = book["命中率排名"]
    assert ranking.max_row == 45
    assert [ranking[f"B{i}"].value for i in range(4, 11)] == [1, 2, 2, 2, 2, 6, 1]
    assert ranking["C4"].value.startswith("HT")
    book.close()


def test_reject_invalid_or_incomplete_export(export):
    get, engine, uid = export
    assert get(uuid4()).status_code == 404
    assert get(k=7).status_code == 422
    assert get(mask="bad").status_code == 422
    assert get(k=1).status_code == 409
    with Session(engine) as db:
        db.get(BacktestJob, uid).status = "running"
        db.commit()
    assert get().status_code == 409
