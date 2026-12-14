from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    ARRAY,
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

_GAME_CHECK = "game IN ('p5', 'qxc')"
_STATUS_CHECK = "status IN ('queued', 'running', 'succeeded', 'failed')"
_MODEL_CHECK = (
    "model_name IN ('uniform', 'bayesian_position', "
    "'decay_position', 'pairwise_bayesian')"
)
_MASK_CHECK = "mask IN ('HT', 'T123', 'T124', 'T134', 'T234', 'EXACT4')"
_MARKET_CHECK = "market IN ('head_tail', 'triple', 'exact4')"


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class AppPreference(Base):
    __tablename__ = "app_preferences"

    name: Mapped[str] = mapped_column(String(32), primary_key=True)
    value: Mapped[dict[str, Any]] = mapped_column(JSON(), nullable=False)


class Draw(Base, TimestampMixin):
    __tablename__ = "draws"
    __table_args__ = (
        UniqueConstraint("game", "issue", name="uq_draws_game_issue"),
        CheckConstraint(_GAME_CHECK, name="ck_draws_game"),
        CheckConstraint("p1 BETWEEN 0 AND 9", name="ck_draws_p1"),
        CheckConstraint("p2 BETWEEN 0 AND 9", name="ck_draws_p2"),
        CheckConstraint("p3 BETWEEN 0 AND 9", name="ck_draws_p3"),
        CheckConstraint("p4 BETWEEN 0 AND 9", name="ck_draws_p4"),
        Index("ix_draws_game_date", "game", "draw_date"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    game: Mapped[str] = mapped_column(String(8), nullable=False)
    issue: Mapped[str] = mapped_column(String(32), nullable=False)
    draw_date: Mapped[date] = mapped_column(Date, nullable=False)
    full_result: Mapped[str] = mapped_column(String(64), nullable=False)
    p1: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    p2: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    p3: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    p4: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    rule_version: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="current",
    )
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    source_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    source_payload: Mapped[dict[str, Any]] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=False,
        default=dict,
    )
    verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    @property
    def digits(self) -> tuple[int, int, int, int]:
        return (self.p1, self.p2, self.p3, self.p4)

    @property
    def four(self) -> str:
        return f"{self.p1}{self.p2}{self.p3}{self.p4}"


class SourceSnapshot(Base):
    __tablename__ = "source_snapshots"
    __table_args__ = (
        CheckConstraint(_GAME_CHECK, name="ck_source_snapshots_game"),
        CheckConstraint("page_no > 0", name="ck_source_snapshots_page_no"),
        CheckConstraint("row_count >= 0", name="ck_source_snapshots_row_count"),
        Index("ix_source_snapshots_game_fetched", "game", "fetched_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    game: Mapped[str] = mapped_column(String(8), nullable=False)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    page_no: Mapped[int] = mapped_column(Integer, nullable=False)
    response_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )


class SourceHealth(Base):
    """采集源健康状态（多源兜底，第 4 项）。

    每个源一行：连续失败计数、冷却截止、最近成功/失败时间与错误。
    Worker 与 API 是两个进程，健康状态必须落库两边才能同时看到；
    只放内存的话，API 进程的健康接口永远是空的。
    """

    __tablename__ = "source_health"

    source: Mapped[str] = mapped_column(String(32), primary_key=True)
    consecutive_failures: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cooldown_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_failure_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    last_latency_ms: Mapped[int | None] = mapped_column(Integer)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class CollectorRun(Base):
    __tablename__ = "collector_runs"
    __table_args__ = (
        CheckConstraint(_GAME_CHECK, name="ck_collector_runs_game"),
        CheckConstraint("mode IN ('recent', 'full')", name="ck_collector_runs_mode"),
        CheckConstraint(_STATUS_CHECK, name="ck_collector_runs_status"),
        CheckConstraint("requested_pages > 0", name="ck_collector_runs_requested_pages"),
        CheckConstraint("pages_fetched >= 0", name="ck_collector_runs_pages_fetched"),
        CheckConstraint("rows_received >= 0", name="ck_collector_runs_rows_received"),
        CheckConstraint("rows_inserted >= 0", name="ck_collector_runs_rows_inserted"),
        CheckConstraint("rows_updated >= 0", name="ck_collector_runs_rows_updated"),
        Index("ix_collector_runs_status_created", "status", "created_at"),
        Index("ix_collector_runs_game_created", "game", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    game: Mapped[str] = mapped_column(String(8), nullable=False)
    mode: Mapped[str] = mapped_column(String(16), nullable=False, default="recent")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued")
    requested_pages: Mapped[int] = mapped_column(Integer, nullable=False)
    pages_fetched: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rows_received: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rows_inserted: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rows_updated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )


class ModelRun(Base):
    __tablename__ = "model_runs"
    __table_args__ = (
        CheckConstraint(_GAME_CHECK, name="ck_model_runs_game"),
        CheckConstraint(_MODEL_CHECK, name="ck_model_runs_model_name"),
        CheckConstraint("train_size > 0", name="ck_model_runs_train_size"),
        Index("ix_model_runs_game_target", "game", "target_issue"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    game: Mapped[str] = mapped_column(String(8), nullable=False)
    target_issue: Mapped[str] = mapped_column(String(32), nullable=False)
    model_name: Mapped[str] = mapped_column(String(40), nullable=False)
    model_version: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="v1",
    )
    train_start_issue: Mapped[str] = mapped_column(String(32), nullable=False)
    train_end_issue: Mapped[str] = mapped_column(String(32), nullable=False)
    train_size: Mapped[int] = mapped_column(Integer, nullable=False)
    parameters: Mapped[dict[str, Any]] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=False,
        default=dict,
    )
    data_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    locked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    rankings: Mapped[list[RankingEntry]] = relationship(
        back_populates="model_run",
        cascade="all, delete-orphan",
    )


class RankingEntry(Base):
    __tablename__ = "ranking_entries"
    __table_args__ = (
        UniqueConstraint(
            "model_run_id",
            "mask",
            "rank",
            name="uq_ranking_run_mask_rank",
        ),
        UniqueConstraint(
            "model_run_id",
            "mask",
            "candidate",
            name="uq_ranking_run_mask_candidate",
        ),
        CheckConstraint(_MARKET_CHECK, name="ck_ranking_entries_market"),
        CheckConstraint(_MASK_CHECK, name="ck_ranking_entries_mask"),
        CheckConstraint("rank > 0", name="ck_ranking_entries_rank"),
        CheckConstraint(
            "probability >= 0 AND probability <= 1",
            name="ck_ranking_entries_probability",
        ),
        Index("ix_ranking_entries_run_mask", "model_run_id", "mask"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    model_run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("model_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    market: Mapped[str] = mapped_column(String(16), nullable=False)
    mask: Mapped[str] = mapped_column(String(16), nullable=False)
    candidate: Mapped[str] = mapped_column(String(8), nullable=False)
    rank: Mapped[int] = mapped_column(Integer, nullable=False)
    probability: Mapped[float] = mapped_column(Float, nullable=False)

    model_run: Mapped[ModelRun] = relationship(back_populates="rankings")


class BacktestJob(Base):
    __tablename__ = "backtest_jobs"
    __table_args__ = (
        CheckConstraint(_GAME_CHECK, name="ck_backtest_jobs_game"),
        CheckConstraint(
            f"({_MODEL_CHECK}) OR model_name = 'ensemble'",
            name="ck_backtest_jobs_model_name",
        ),
        CheckConstraint(_STATUS_CHECK, name="ck_backtest_jobs_status"),
        CheckConstraint("min_train_size >= 30", name="ck_backtest_jobs_min_train_size"),
        CheckConstraint("progress_current >= 0", name="ck_backtest_jobs_progress_current"),
        CheckConstraint("progress_total >= 0", name="ck_backtest_jobs_progress_total"),
        CheckConstraint(
            "max_targets IS NULL OR max_targets >= 10",
            name="ck_backtest_jobs_max_targets",
        ),
        Index("ix_backtest_jobs_status_created", "status", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    game: Mapped[str] = mapped_column(String(8), nullable=False)
    model_name: Mapped[str] = mapped_column(String(40), nullable=False)
    parameters: Mapped[dict[str, Any]] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=False,
        default=dict,
    )
    min_train_size: Mapped[int] = mapped_column(Integer, nullable=False, default=500)
    k_values: Mapped[list[int]] = mapped_column(
        JSON().with_variant(ARRAY(Integer), "postgresql"), nullable=False
    )
    max_targets: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued")
    progress_current: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    progress_total: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    summary: Mapped[dict[str, Any] | None] = mapped_column(JSON().with_variant(JSONB(), "postgresql"))
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    results: Mapped[list[BacktestResult]] = relationship(
        back_populates="job",
        cascade="all, delete-orphan",
    )


class BacktestResult(Base):
    __tablename__ = "backtest_results"
    __table_args__ = (
        UniqueConstraint(
            "job_id",
            "target_issue",
            "mask",
            "k",
            name="uq_backtest_result_target_mask_k",
        ),
        CheckConstraint(_MARKET_CHECK, name="ck_backtest_results_market"),
        CheckConstraint(_MASK_CHECK, name="ck_backtest_results_mask"),
        CheckConstraint("k > 0", name="ck_backtest_results_k"),
        CheckConstraint("actual_rank > 0", name="ck_backtest_results_actual_rank"),
        CheckConstraint(
            "baseline_probability >= 0 AND baseline_probability <= 1",
            name="ck_backtest_results_baseline_probability",
        ),
        CheckConstraint(
            "selected_probability_mass >= 0 AND selected_probability_mass <= 1",
            name="ck_backtest_results_selected_probability_mass",
        ),
        Index("ix_backtest_results_job_mask_k", "job_id", "mask", "k"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("backtest_jobs.id", ondelete="CASCADE"),
        nullable=False,
    )
    target_issue: Mapped[str] = mapped_column(String(32), nullable=False)
    target_date: Mapped[date] = mapped_column(Date, nullable=False)
    market: Mapped[str] = mapped_column(String(16), nullable=False)
    mask: Mapped[str] = mapped_column(String(16), nullable=False)
    k: Mapped[int] = mapped_column(Integer, nullable=False)
    hit: Mapped[bool] = mapped_column(Boolean, nullable=False)
    actual_candidate: Mapped[str] = mapped_column(String(8), nullable=False)
    actual_rank: Mapped[int] = mapped_column(Integer, nullable=False)
    baseline_probability: Mapped[float] = mapped_column(Float, nullable=False)
    selected_probability_mass: Mapped[float] = mapped_column(Float, nullable=False)

    job: Mapped[BacktestJob] = relationship(back_populates="results")
