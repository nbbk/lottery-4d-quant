"""Create the initial PostgreSQL research schema.

Revision ID: 20260903_0001
Revises:
Create Date: 2026-09-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260903_0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_GAME_CHECK = "game IN ('p5', 'qxc')"
_STATUS_CHECK = "status IN ('queued', 'running', 'succeeded', 'failed')"
_MODEL_CHECK = (
    "model_name IN ('uniform', 'bayesian_position', "
    "'decay_position', 'pairwise_bayesian')"
)
_MASK_CHECK = "mask IN ('HT', 'T123', 'T124', 'T134', 'T234', 'EXACT4')"
_MARKET_CHECK = "market IN ('head_tail', 'triple', 'exact4')"


def upgrade() -> None:
    op.create_table(
        "draws",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("game", sa.String(length=8), nullable=False),
        sa.Column("issue", sa.String(length=32), nullable=False),
        sa.Column("draw_date", sa.Date(), nullable=False),
        sa.Column("full_result", sa.String(length=64), nullable=False),
        sa.Column("p1", sa.SmallInteger(), nullable=False),
        sa.Column("p2", sa.SmallInteger(), nullable=False),
        sa.Column("p3", sa.SmallInteger(), nullable=False),
        sa.Column("p4", sa.SmallInteger(), nullable=False),
        sa.Column("rule_version", sa.String(length=32), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("source_hash", sa.String(length=64), nullable=False),
        sa.Column("source_payload", sa.JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=False),
        sa.Column("verified", sa.Boolean(), nullable=False),
        sa.Column(
            "fetched_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(_GAME_CHECK, name="ck_draws_game"),
        sa.CheckConstraint("p1 BETWEEN 0 AND 9", name="ck_draws_p1"),
        sa.CheckConstraint("p2 BETWEEN 0 AND 9", name="ck_draws_p2"),
        sa.CheckConstraint("p3 BETWEEN 0 AND 9", name="ck_draws_p3"),
        sa.CheckConstraint("p4 BETWEEN 0 AND 9", name="ck_draws_p4"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("game", "issue", name="uq_draws_game_issue"),
    )
    op.create_index("ix_draws_game_date", "draws", ["game", "draw_date"])

    op.create_table(
        "source_snapshots",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("game", sa.String(length=8), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("page_no", sa.Integer(), nullable=False),
        sa.Column("response_hash", sa.String(length=64), nullable=False),
        sa.Column("row_count", sa.Integer(), nullable=False),
        sa.Column(
            "fetched_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(_GAME_CHECK, name="ck_source_snapshots_game"),
        sa.CheckConstraint("page_no > 0", name="ck_source_snapshots_page_no"),
        sa.CheckConstraint("row_count >= 0", name="ck_source_snapshots_row_count"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_source_snapshots_game_fetched",
        "source_snapshots",
        ["game", "fetched_at"],
    )

    op.create_table(
        "collector_runs",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("game", sa.String(length=8), nullable=False),
        sa.Column("mode", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("requested_pages", sa.Integer(), nullable=False),
        sa.Column("pages_fetched", sa.Integer(), nullable=False),
        sa.Column("rows_received", sa.Integer(), nullable=False),
        sa.Column("rows_inserted", sa.Integer(), nullable=False),
        sa.Column("rows_updated", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(_GAME_CHECK, name="ck_collector_runs_game"),
        sa.CheckConstraint("mode IN ('recent', 'full')", name="ck_collector_runs_mode"),
        sa.CheckConstraint(_STATUS_CHECK, name="ck_collector_runs_status"),
        sa.CheckConstraint(
            "requested_pages > 0",
            name="ck_collector_runs_requested_pages",
        ),
        sa.CheckConstraint(
            "pages_fetched >= 0",
            name="ck_collector_runs_pages_fetched",
        ),
        sa.CheckConstraint(
            "rows_received >= 0",
            name="ck_collector_runs_rows_received",
        ),
        sa.CheckConstraint(
            "rows_inserted >= 0",
            name="ck_collector_runs_rows_inserted",
        ),
        sa.CheckConstraint(
            "rows_updated >= 0",
            name="ck_collector_runs_rows_updated",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_collector_runs_status_created",
        "collector_runs",
        ["status", "created_at"],
    )
    op.create_index(
        "ix_collector_runs_game_created",
        "collector_runs",
        ["game", "created_at"],
    )

    op.create_table(
        "model_runs",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("game", sa.String(length=8), nullable=False),
        sa.Column("target_issue", sa.String(length=32), nullable=False),
        sa.Column("model_name", sa.String(length=40), nullable=False),
        sa.Column("model_version", sa.String(length=16), nullable=False),
        sa.Column("train_start_issue", sa.String(length=32), nullable=False),
        sa.Column("train_end_issue", sa.String(length=32), nullable=False),
        sa.Column("train_size", sa.Integer(), nullable=False),
        sa.Column("parameters", sa.JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=False),
        sa.Column("data_hash", sa.String(length=64), nullable=False),
        sa.Column("locked", sa.Boolean(), nullable=False),
        sa.Column(
            "generated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(_GAME_CHECK, name="ck_model_runs_game"),
        sa.CheckConstraint(_MODEL_CHECK, name="ck_model_runs_model_name"),
        sa.CheckConstraint("train_size > 0", name="ck_model_runs_train_size"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_model_runs_game_target",
        "model_runs",
        ["game", "target_issue"],
    )

    op.create_table(
        "backtest_jobs",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("game", sa.String(length=8), nullable=False),
        sa.Column("model_name", sa.String(length=40), nullable=False),
        sa.Column("parameters", sa.JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=False),
        sa.Column("min_train_size", sa.Integer(), nullable=False),
        sa.Column("k_values", sa.JSON().with_variant(postgresql.ARRAY(sa.Integer()), "postgresql"), nullable=False),
        sa.Column("max_targets", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("progress_current", sa.Integer(), nullable=False),
        sa.Column("progress_total", sa.Integer(), nullable=False),
        sa.Column("summary", sa.JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(_GAME_CHECK, name="ck_backtest_jobs_game"),
        sa.CheckConstraint(_MODEL_CHECK, name="ck_backtest_jobs_model_name"),
        sa.CheckConstraint(_STATUS_CHECK, name="ck_backtest_jobs_status"),
        sa.CheckConstraint(
            "min_train_size >= 30",
            name="ck_backtest_jobs_min_train_size",
        ),
        sa.CheckConstraint(
            "progress_current >= 0",
            name="ck_backtest_jobs_progress_current",
        ),
        sa.CheckConstraint(
            "progress_total >= 0",
            name="ck_backtest_jobs_progress_total",
        ),
        sa.CheckConstraint(
            "max_targets IS NULL OR max_targets >= 10",
            name="ck_backtest_jobs_max_targets",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_backtest_jobs_status_created",
        "backtest_jobs",
        ["status", "created_at"],
    )

    op.create_table(
        "ranking_entries",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("model_run_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("market", sa.String(length=16), nullable=False),
        sa.Column("mask", sa.String(length=16), nullable=False),
        sa.Column("candidate", sa.String(length=8), nullable=False),
        sa.Column("rank", sa.Integer(), nullable=False),
        sa.Column("probability", sa.Float(), nullable=False),
        sa.CheckConstraint(_MARKET_CHECK, name="ck_ranking_entries_market"),
        sa.CheckConstraint(_MASK_CHECK, name="ck_ranking_entries_mask"),
        sa.CheckConstraint("rank > 0", name="ck_ranking_entries_rank"),
        sa.CheckConstraint(
            "probability >= 0 AND probability <= 1",
            name="ck_ranking_entries_probability",
        ),
        sa.ForeignKeyConstraint(
            ["model_run_id"],
            ["model_runs.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "model_run_id",
            "mask",
            "candidate",
            name="uq_ranking_run_mask_candidate",
        ),
        sa.UniqueConstraint(
            "model_run_id",
            "mask",
            "rank",
            name="uq_ranking_run_mask_rank",
        ),
    )
    op.create_index(
        "ix_ranking_entries_run_mask",
        "ranking_entries",
        ["model_run_id", "mask"],
    )

    op.create_table(
        "backtest_results",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("job_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("target_issue", sa.String(length=32), nullable=False),
        sa.Column("target_date", sa.Date(), nullable=False),
        sa.Column("market", sa.String(length=16), nullable=False),
        sa.Column("mask", sa.String(length=16), nullable=False),
        sa.Column("k", sa.Integer(), nullable=False),
        sa.Column("hit", sa.Boolean(), nullable=False),
        sa.Column("actual_candidate", sa.String(length=8), nullable=False),
        sa.Column("actual_rank", sa.Integer(), nullable=False),
        sa.Column("baseline_probability", sa.Float(), nullable=False),
        sa.Column("selected_probability_mass", sa.Float(), nullable=False),
        sa.CheckConstraint(_MARKET_CHECK, name="ck_backtest_results_market"),
        sa.CheckConstraint(_MASK_CHECK, name="ck_backtest_results_mask"),
        sa.CheckConstraint("k > 0", name="ck_backtest_results_k"),
        sa.CheckConstraint(
            "actual_rank > 0",
            name="ck_backtest_results_actual_rank",
        ),
        sa.CheckConstraint(
            "baseline_probability >= 0 AND baseline_probability <= 1",
            name="ck_backtest_results_baseline_probability",
        ),
        sa.CheckConstraint(
            "selected_probability_mass >= 0 AND selected_probability_mass <= 1",
            name="ck_backtest_results_selected_probability_mass",
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["backtest_jobs.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "job_id",
            "target_issue",
            "mask",
            "k",
            name="uq_backtest_result_target_mask_k",
        ),
    )
    op.create_index(
        "ix_backtest_results_job_mask_k",
        "backtest_results",
        ["job_id", "mask", "k"],
    )


def downgrade() -> None:
    op.drop_index("ix_backtest_results_job_mask_k", table_name="backtest_results")
    op.drop_table("backtest_results")
    op.drop_index("ix_ranking_entries_run_mask", table_name="ranking_entries")
    op.drop_table("ranking_entries")
    op.drop_index("ix_backtest_jobs_status_created", table_name="backtest_jobs")
    op.drop_table("backtest_jobs")
    op.drop_index("ix_model_runs_game_target", table_name="model_runs")
    op.drop_table("model_runs")
    op.drop_index("ix_collector_runs_game_created", table_name="collector_runs")
    op.drop_index("ix_collector_runs_status_created", table_name="collector_runs")
    op.drop_table("collector_runs")
    op.drop_index(
        "ix_source_snapshots_game_fetched",
        table_name="source_snapshots",
    )
    op.drop_table("source_snapshots")
    op.drop_index("ix_draws_game_date", table_name="draws")
    op.drop_table("draws")
